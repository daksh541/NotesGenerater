import React, { useEffect, useState } from 'react';
import {
    AlertTriangle,
    CreditCard,
    Download,
    ShieldCheck,
    Trash2,
} from 'lucide-react';
import { lectraApi } from '../../services/lectraApi';
import {
    BillingTransaction,
    PlanQuotaConfig,
    SubscriptionRecord,
    UsageSummary,
    UserProfile,
} from '../../types/lectra';

interface BillingAndPrivacyPanelProps {
    userProfile: UserProfile;
    onNotify: (msg: string) => void;
    onAccountDeleted: () => void;
}

export const BillingAndPrivacyPanel: React.FC<BillingAndPrivacyPanelProps> = ({
    userProfile,
    onNotify,
    onAccountDeleted,
}) => {
    const [subscription, setSubscription] = useState<SubscriptionRecord | null>(null);
    const [usage, setUsage] = useState<UsageSummary | null>(null);
    const [plans, setPlans] = useState<PlanQuotaConfig[]>([]);
    const [history, setHistory] = useState<BillingTransaction[]>([]);
    const [provider, setProvider] = useState<'stripe' | 'razorpay' | 'sandbox'>('stripe');
    const [currency, setCurrency] = useState<'USD' | 'INR'>('USD');
    const [busy, setBusy] = useState(false);

    // Privacy / Deletion state
    const [confirmEmail, setConfirmEmail] = useState('');
    const [deleting, setDeleting] = useState(false);

    const loadBilling = async () => {
        try {
            const [subRes, plansRes, histRes] = await Promise.all([
                lectraApi.getMySubscription(),
                lectraApi.getBillingPlans(),
                lectraApi.getBillingHistory(),
            ]);
            setSubscription(subRes.subscription);
            setUsage(subRes.usage);
            setPlans(plansRes.plans || []);
            setHistory(histRes.transactions || []);
        } catch {
            // Unauthenticated or offline
        }
    };

    useEffect(() => {
        loadBilling();
    }, []);

    const handleUpgrade = async (plan: 'free' | 'student_plus' | 'institution') => {
        setBusy(true);
        try {
            const res = await lectraApi.checkoutSubscription({ plan, provider, currency });
            onNotify(res.message);
            await loadBilling();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Billing update failed.');
        } finally {
            setBusy(false);
        }
    };

    const handleCancel = async () => {
        setBusy(true);
        try {
            const res = await lectraApi.cancelSubscription(false);
            onNotify(res.message);
            await loadBilling();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not cancel subscription.');
        } finally {
            setBusy(false);
        }
    };

    const handleExportData = async () => {
        try {
            const data = await lectraApi.exportAccountData();
            const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `LECTRA_Personal_Data_${userProfile.id}.json`;
            a.click();
            URL.revokeObjectURL(url);
            onNotify('Personal data archive downloaded.');
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Could not export personal data.');
        }
    };

    const handleDeleteAccount = async (e: React.FormEvent) => {
        e.preventDefault();
        setDeleting(true);
        try {
            await lectraApi.deleteAccount(confirmEmail);
            onNotify('Account permanently deleted.');
            onAccountDeleted();
        } catch (err: any) {
            onNotify(err?.response?.data?.detail || 'Email confirmation mismatch.');
        } finally {
            setDeleting(false);
        }
    };

    const usageRows = usage
        ? [
              { label: 'Monthly Note Generations', used: usage.note_generations_used, limit: usage.note_generations_limit, unit: '' },
              { label: 'Monthly Document Uploads', used: usage.uploads_used, limit: usage.uploads_limit, unit: '' },
              { label: 'Storage Consumed', used: usage.storage_used_mb, limit: usage.storage_limit_mb, unit: ' MB' },
              { label: 'Study Kits Generated', used: usage.study_kits_used, limit: usage.study_kits_limit, unit: '' },
          ]
        : [];

    return (
        <div className="space-y-6">
            {/* Billing & Usage Quotas */}
            <section className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 dark:border-slate-800 p-6 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                        <CreditCard className="w-5 h-5 text-[#0D9467]" />
                        <div>
                            <h2 className="text-base font-extrabold text-[#0D1C15] dark:text-white">
                                Subscription &amp; Monthly AI Allowance
                            </h2>
                            <p className="text-xs text-[#0D1C15]/60 dark:text-slate-400">
                                Current Plan: <strong className="uppercase text-[#0D9467]">{subscription?.plan || 'free'}</strong> · Status: {subscription?.status || 'active'}
                            </p>
                        </div>
                    </div>
                    <div className="flex items-center gap-2">
                        <select
                            aria-label="Billing provider"
                            value={provider}
                            onChange={(e) => {
                                const p = e.target.value as any;
                                setProvider(p);
                                if (p === 'razorpay') setCurrency('INR');
                                if (p === 'stripe') setCurrency('USD');
                            }}
                            className="px-2.5 py-1.5 rounded-lg border border-[#0D1C15]/15 bg-[#F7F5F0] dark:bg-slate-800 text-xs font-bold"
                        >
                            <option value="stripe">Stripe (Sandbox · USD)</option>
                            <option value="razorpay">Razorpay (Sandbox · INR)</option>
                            <option value="sandbox">LECTRA Sandbox</option>
                        </select>
                    </div>
                </div>

                {/* Quota Bars */}
                {usageRows.length > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        {usageRows.map((row) => {
                            const pct = Math.min(100, Math.round((row.used / Math.max(row.limit, 1)) * 100));
                            return (
                                <div key={row.label} className="p-3.5 rounded-xl bg-[#F7F5F0] dark:bg-slate-800/70 space-y-1.5">
                                    <div className="flex justify-between text-xs font-bold">
                                        <span>{row.label}</span>
                                        <span className="text-[#0D9467]">{row.used}{row.unit} / {row.limit}{row.unit}</span>
                                    </div>
                                    <div className="h-2 rounded-full bg-[#0D1C15]/10 overflow-hidden">
                                        <div className="h-full bg-[#0D9467] rounded-full transition-all" style={{ width: `${pct}%` }} />
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}

                {/* Plan Switcher */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-1">
                    {plans.map((p) => {
                        const isCurrent = (subscription?.plan || 'free') === p.plan;
                        const price = currency === 'INR' ? `₹${p.price_monthly_inr}` : `$${p.price_monthly_usd}`;
                        return (
                            <div key={p.plan} className={`rounded-xl p-4 border ${isCurrent ? 'border-[#0D9467] bg-[#EDF2EC]/60 dark:bg-slate-800' : 'border-[#0D1C15]/10'}`}>
                                <div className="flex justify-between items-center">
                                    <span className="font-extrabold text-sm">{p.display_name}</span>
                                    <span className="font-mono text-xs font-bold text-[#0D9467]">{price}/mo</span>
                                </div>
                                <p className="text-[11px] text-[#0D1C15]/65 dark:text-slate-400 mt-1">
                                    {p.monthly_note_generations} notes · {p.storage_limit_mb} MB · {p.export_formats.join('/').toUpperCase()}
                                </p>
                                <button
                                    type="button"
                                    disabled={busy || isCurrent}
                                    onClick={() => handleUpgrade(p.plan)}
                                    className="mt-3 w-full py-2 rounded-lg bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold disabled:opacity-40 transition-colors"
                                >
                                    {isCurrent ? 'Current Plan' : `Switch to ${p.display_name}`}
                                </button>
                            </div>
                        );
                    })}
                </div>

                {subscription && subscription.plan !== 'free' && !subscription.cancel_at_period_end && (
                    <div className="pt-2 flex justify-end">
                        <button type="button" onClick={handleCancel} disabled={busy} className="text-xs font-bold text-red-600 hover:underline">
                            Cancel subscription at period end
                        </button>
                    </div>
                )}

                {/* Billing History */}
                {history.length > 0 && (
                    <div className="pt-3 border-t border-[#0D1C15]/10 space-y-2">
                        <h3 className="text-xs font-bold uppercase text-[#0D9467]">Billing History</h3>
                        <div className="space-y-1.5">
                            {history.slice(0, 6).map((t) => (
                                <div key={t.id} className="flex items-center justify-between text-xs py-1.5 px-3 rounded-lg bg-[#F7F5F0] dark:bg-slate-800">
                                    <span>{t.description}</span>
                                    <span className="font-mono font-bold">
                                        {t.currency} {t.amount} · <span className={t.status === 'succeeded' ? 'text-[#0D9467]' : 'text-red-600'}>{t.status}</span>
                                    </span>
                                </div>
                            ))}
                        </div>
                    </div>
                )}
            </section>

            {/* Privacy, Data Export & Account Deletion */}
            <section className="bg-white dark:bg-slate-900 rounded-2xl border border-[#0D1C15]/10 dark:border-slate-800 p-6 space-y-5">
                <div className="flex items-center gap-2.5">
                    <ShieldCheck className="w-5 h-5 text-[#0D9467]" />
                    <div>
                        <h2 className="text-base font-extrabold text-[#0D1C15] dark:text-white">Privacy, Data Export &amp; Account Deletion</h2>
                        <p className="text-xs text-[#0D1C15]/60 dark:text-slate-400">
                            Download a portable JSON archive of all your LECTRA records or permanently erase your account.
                        </p>
                    </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-xl bg-[#EDF2EC] dark:bg-slate-800">
                    <div>
                        <div className="text-sm font-bold text-[#0D1C15] dark:text-white">Export Personal Data (JSON)</div>
                        <div className="text-xs text-[#0D1C15]/70 dark:text-slate-400">Includes profile, workspaces, notes, enrollments, quiz attempts, and billing history.</div>
                    </div>
                    <button
                        type="button"
                        onClick={handleExportData}
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white text-xs font-bold transition-colors"
                    >
                        <Download className="w-3.5 h-3.5" />
                        Download My Data
                    </button>
                </div>

                <form onSubmit={handleDeleteAccount} className="p-4 rounded-xl border border-red-200 bg-red-50/60 dark:bg-red-950/20 space-y-3">
                    <div className="flex items-start gap-2 text-red-700 dark:text-red-400">
                        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                        <div>
                            <div className="text-sm font-bold">Danger Zone: Delete Account Permanently</div>
                            <p className="text-xs">
                                Type your email (<strong>{userProfile.email}</strong>) to permanently delete your account, active sessions, private notes, and uploaded files.
                            </p>
                        </div>
                    </div>
                    <div className="flex flex-col sm:flex-row gap-2">
                        <input
                            type="email"
                            required
                            value={confirmEmail}
                            onChange={(e) => setConfirmEmail(e.target.value)}
                            placeholder={userProfile.email}
                            aria-label="Confirm account email for deletion"
                            className="flex-1 px-3 py-2 rounded-lg border border-red-300 bg-white text-xs"
                        />
                        <button
                            type="submit"
                            disabled={deleting || confirmEmail.trim().toLowerCase() !== userProfile.email.toLowerCase()}
                            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-xs font-bold disabled:opacity-40"
                        >
                            <Trash2 className="w-3.5 h-3.5" />
                            {deleting ? 'Deleting...' : 'Delete My Account'}
                        </button>
                    </div>
                </form>
            </section>
        </div>
    );
};
