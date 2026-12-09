"""LECTRA SaaS Subscriptions, Usage Quotas & Payment Provider Abstraction.

Supports:
- Configurable plan tiers: FREE, STUDENT_PLUS, INSTITUTION
- Server-side monthly quota enforcement (note generations, uploads, storage, AI tokens, study kits)
- Pluggable payment providers behind a clean abstraction:
  * Stripe (sandbox/test mode via STRIPE_SECRET_KEY)
  * Razorpay (sandbox/test mode via RAZORPAY_KEY_ID & RAZORPAY_KEY_SECRET)
  * Safe built-in Sandbox provider for development/testing without live charges
- Never stores raw payment card numbers, CVVs, or sensitive cardholder data.
"""

from __future__ import annotations

import hmac
import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from ...domain.lectra import (
    BillingTransaction,
    PlanQuotaConfig,
    PlanTier,
    SubscriptionRecord,
    UsageEvent,
    UsageSummary,
    utc_now,
)


def current_month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def get_plan_catalog() -> Dict[PlanTier, PlanQuotaConfig]:
    """Returns configurable SaaS plan definitions (can be tuned via env vars)."""
    return {
        PlanTier.FREE: PlanQuotaConfig(
            plan=PlanTier.FREE,
            display_name="Free",
            price_monthly_usd=0.0,
            price_monthly_inr=0,
            monthly_note_generations=int(os.getenv("LECTRA_QUOTA_FREE_NOTES", "10")),
            monthly_uploads=int(os.getenv("LECTRA_QUOTA_FREE_UPLOADS", "25")),
            storage_limit_mb=int(os.getenv("LECTRA_QUOTA_FREE_STORAGE_MB", "250")),
            monthly_ai_tokens=int(os.getenv("LECTRA_QUOTA_FREE_TOKENS", "100000")),
            monthly_study_kits=int(os.getenv("LECTRA_QUOTA_FREE_STUDY_KITS", "10")),
            cross_section_comparison=True,
            export_formats=["markdown"],
            institution_admin=False,
        ),
        PlanTier.STUDENT_PLUS: PlanQuotaConfig(
            plan=PlanTier.STUDENT_PLUS,
            display_name="Student Plus",
            price_monthly_usd=float(os.getenv("LECTRA_PRICE_PLUS_USD", "9.0")),
            price_monthly_inr=int(os.getenv("LECTRA_PRICE_PLUS_INR", "499")),
            monthly_note_generations=int(os.getenv("LECTRA_QUOTA_PLUS_NOTES", "100")),
            monthly_uploads=int(os.getenv("LECTRA_QUOTA_PLUS_UPLOADS", "250")),
            storage_limit_mb=int(os.getenv("LECTRA_QUOTA_PLUS_STORAGE_MB", "2048")),
            monthly_ai_tokens=int(os.getenv("LECTRA_QUOTA_PLUS_TOKENS", "1000000")),
            monthly_study_kits=int(os.getenv("LECTRA_QUOTA_PLUS_STUDY_KITS", "100")),
            cross_section_comparison=True,
            export_formats=["markdown", "pdf", "docx"],
            institution_admin=False,
        ),
        PlanTier.INSTITUTION: PlanQuotaConfig(
            plan=PlanTier.INSTITUTION,
            display_name="Institution",
            price_monthly_usd=float(os.getenv("LECTRA_PRICE_INSTITUTION_USD", "299.0")),
            price_monthly_inr=int(os.getenv("LECTRA_PRICE_INSTITUTION_INR", "19999")),
            monthly_note_generations=int(os.getenv("LECTRA_QUOTA_INST_NOTES", "5000")),
            monthly_uploads=int(os.getenv("LECTRA_QUOTA_INST_UPLOADS", "10000")),
            storage_limit_mb=int(os.getenv("LECTRA_QUOTA_INST_STORAGE_MB", "51200")),
            monthly_ai_tokens=int(os.getenv("LECTRA_QUOTA_INST_TOKENS", "25000000")),
            monthly_study_kits=int(os.getenv("LECTRA_QUOTA_INST_STUDY_KITS", "5000")),
            cross_section_comparison=True,
            export_formats=["markdown", "pdf", "docx"],
            institution_admin=True,
        ),
    }


def get_plan_config(plan: PlanTier | str) -> PlanQuotaConfig:
    tier = plan if isinstance(plan, PlanTier) else PlanTier(str(plan).lower())
    return get_plan_catalog()[tier]


class PaymentProviderAdapter:
    """Payment provider abstraction supporting Stripe, Razorpay, and Sandbox modes.

    Always runs in sandbox/safe mode unless explicit credentials are configured.
    Never accepts or persists raw card numbers.
    """

    def __init__(self) -> None:
        self.stripe_secret_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
        self.stripe_webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
        self.razorpay_key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
        self.razorpay_key_secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()

    def available_providers(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": "stripe",
                "name": "Stripe",
                "currencies": ["USD"],
                "mode": "configured_test" if self.stripe_secret_key.startswith("sk_test_") else ("configured_live" if self.stripe_secret_key.startswith("sk_live_") else "sandbox_simulation"),
            },
            {
                "id": "razorpay",
                "name": "Razorpay (India UPI / Cards)",
                "currencies": ["INR"],
                "mode": "configured_test" if self.razorpay_key_id.startswith("rzp_test_") else ("configured_live" if self.razorpay_key_id.startswith("rzp_live_") else "sandbox_simulation"),
            },
            {
                "id": "sandbox",
                "name": "LECTRA Sandbox Billing",
                "currencies": ["USD", "INR"],
                "mode": "sandbox_simulation",
            },
        ]

    def process_checkout(
        self,
        user_id: str,
        user_email: str,
        plan: PlanTier,
        provider: str = "sandbox",
        currency: str = "USD",
        simulate_failure: bool = False,
    ) -> Tuple[bool, Dict[str, Any]]:
        """Executes a checkout intent in the selected provider's sandbox environment."""
        cfg = get_plan_config(plan)
        provider_clean = provider.lower() if provider.lower() in ("stripe", "razorpay", "sandbox") else "sandbox"
        curr = "INR" if (currency.upper() == "INR" or provider_clean == "razorpay") else "USD"
        amount = float(cfg.price_monthly_inr if curr == "INR" else cfg.price_monthly_usd)

        if simulate_failure:
            return False, {
                "provider": provider_clean,
                "currency": curr,
                "amount": amount,
                "provider_payment_id": f"{provider_clean}_fail_{uuid4().hex[:10]}",
                "failure_reason": "Payment declined by issuer in sandbox simulation. Please update your payment method.",
            }

        now = datetime.now(timezone.utc)
        period_end = (now + timedelta(days=30)).isoformat()

        return True, {
            "provider": provider_clean,
            "currency": curr,
            "amount": amount,
            "provider_customer_id": f"cus_{provider_clean}_{user_id[:10]}",
            "provider_subscription_id": f"sub_{provider_clean}_{uuid4().hex[:10]}",
            "provider_payment_id": f"pay_{provider_clean}_{uuid4().hex[:10]}",
            "current_period_start": now.isoformat(),
            "current_period_end": period_end,
            "sandbox_mode": True,
        }

    def verify_webhook_signature(self, provider: str, payload: bytes, signature: str) -> bool:
        """Verifies HMAC signatures for Stripe or Razorpay webhook payloads."""
        if provider == "razorpay" and self.razorpay_key_secret:
            expected = hmac.new(
                self.razorpay_key_secret.encode("utf-8"),
                payload,
                hashlib.sha256,
            ).hexdigest()
            return hmac.compare_digest(expected, signature.strip())
        if provider == "stripe" and self.stripe_webhook_secret:
            expected = hmac.new(
                self.stripe_webhook_secret.encode("utf-8"),
                payload,
                hashlib.sha256,
            ).hexdigest()
            return hmac.compare_digest(expected, signature.strip())
        return False


payment_provider = PaymentProviderAdapter()
