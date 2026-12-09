import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { PublicLayout } from '../public/PublicLayout';
import {
    PublicHomePage,
    PublicPricingPage,
    PublicHowItWorksPage,
} from '../public/PublicHomeAndProductPages';
import { PublicContactPage, PublicFAQPage, PublicLegalPage } from '../public/PublicInfoAndLegalPages';
import { AdminPortalView } from './AdminPortalView';

vi.mock('../../services/lectraApi', () => ({
    lectraApi: {
        getPublicStats: vi.fn().mockResolvedValue({
            universities_count: 3,
            subjects_count: 8,
            professors_count: 5,
            shared_notes_count: 14,
            sections_supported: 9,
            plans: [],
        }),
        getBillingPlans: vi.fn().mockResolvedValue({
            plans: [
                {
                    plan: 'free',
                    display_name: 'Free',
                    price_monthly_usd: 0,
                    price_monthly_inr: 0,
                    monthly_note_generations: 10,
                    monthly_uploads: 25,
                    storage_limit_mb: 250,
                    monthly_ai_tokens: 100000,
                    monthly_study_kits: 10,
                    cross_section_comparison: true,
                    export_formats: ['markdown'],
                    institution_admin: false,
                },
                {
                    plan: 'student_plus',
                    display_name: 'Student Plus',
                    price_monthly_usd: 9,
                    price_monthly_inr: 499,
                    monthly_note_generations: 100,
                    monthly_uploads: 250,
                    storage_limit_mb: 2048,
                    monthly_ai_tokens: 1000000,
                    monthly_study_kits: 100,
                    cross_section_comparison: true,
                    export_formats: ['markdown', 'pdf', 'docx'],
                    institution_admin: false,
                },
            ],
            providers: [],
        }),
        submitContactInquiry: vi.fn().mockResolvedValue({
            message: 'Received',
            inquiry_id: 'inq_test123',
            created_at: '2026-12-08T00:00:00Z',
        }),
    },
}));

describe('LECTRA Public Marketing Website & SaaS Views', () => {
    beforeEach(() => {
        window.scrollTo = vi.fn();
    });

    it('renders the Homepage hero headline, CTAs, and interactive product preview tabs', () => {
        const onNav = vi.fn();
        const onAuth = vi.fn();
        render(
            <PublicLayout currentPath="/" isAuthenticated={false} onNavigate={onNav} onOpenAuth={onAuth}>
                <PublicHomePage onNavigate={onNav} onOpenAuth={onAuth} />
            </PublicLayout>
        );

        expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
            /Your Classroom Has Nine Sections\. Your Notes Should Have Them All\./i
        );
        expect(screen.getAllByRole('button', { name: /Get Started Free/i }).length).toBeGreaterThan(0);
        expect(screen.getByRole('button', { name: /Explore How It Works/i })).toBeInTheDocument();

        // Switch interactive preview tab to Nine-Section Vault
        fireEvent.click(screen.getByRole('tab', { name: /Nine-Section Vault/i }));
        expect(screen.getByText(/Nine-Section Academic Vault \(Sections A – I\)/i)).toBeInTheDocument();
    });

    it('renders Pricing page and switches currency between USD and INR', async () => {
        render(<PublicPricingPage onNavigate={vi.fn()} onOpenAuth={vi.fn()} />);
        expect(await screen.findByText('$9')).toBeInTheDocument();

        fireEvent.click(screen.getByRole('button', { name: /INR/i }));
        expect(await screen.findByText('₹499')).toBeInTheDocument();
    });

    it('renders How It Works, FAQ accordions, and Account Deletion legal page', () => {
        render(<PublicHowItWorksPage onNavigate={vi.fn()} onOpenAuth={vi.fn()} />);
        expect(screen.getByText(/Capture your professor’s whiteboard/i)).toBeInTheDocument();

        render(<PublicFAQPage onNavigate={vi.fn()} onOpenAuth={vi.fn()} />);
        expect(screen.getByText(/Are my uploaded whiteboard photos and notes private by default\?/i)).toBeInTheDocument();

        render(<PublicLegalPage kind="account-deletion" isAuthenticated={false} onNavigate={vi.fn()} onOpenAuth={vi.fn()} />);
        expect(screen.getByText(/How to Delete Your LECTRA Account/i)).toBeInTheDocument();
    });

    it('submits Contact inquiry form and displays confirmation reference ID', async () => {
        render(<PublicContactPage />);
        fireEvent.change(screen.getByLabelText(/Full Name/i), { target: { value: 'Dr. Priya Nair' } });
        fireEvent.change(screen.getByLabelText(/Email Address/i), { target: { value: 'priya@university.edu' } });
        fireEvent.change(screen.getByLabelText(/Message/i), { target: { value: 'Requesting institutional demo for Fall 2026.' } });
        fireEvent.click(screen.getByRole('button', { name: /Send Message/i }));

        expect(await screen.findByText(/inq_test123/i)).toBeInTheDocument();
    });

    it('restricts AdminPortalView for standard student role', () => {
        render(
            <AdminPortalView
                userProfile={{
                    id: 'usr_1',
                    email: 'student@uni.edu',
                    full_name: 'Student One',
                    university: 'Stanford',
                    course: 'CS',
                    section: 'A',
                    role: 'student',
                    created_at: '2026-12-08',
                }}
                onNotify={vi.fn()}
            />
        );
        expect(screen.getByText(/Institutional Access Restricted/i)).toBeInTheDocument();
    });
});
