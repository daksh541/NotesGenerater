import React, { useState } from 'react';
import { CheckCircle2, HelpCircle, Mail, Search, Shield, Trash2 } from 'lucide-react';
import { lectraApi } from '../../services/lectraApi';

interface PublicInfoPageProps {
    onNavigate: (path: string) => void;
    onOpenAuth: (mode: 'login' | 'signup') => void;
    isAuthenticated?: boolean;
}

// =============================================================================
// ABOUT LECTRA
// =============================================================================
export const PublicAboutPage: React.FC<PublicInfoPageProps> = ({ onOpenAuth, onNavigate }) => (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-10">
        <div className="space-y-4">
            <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">About LECTRA</span>
            <h1 className="text-4xl font-extrabold tracking-tight text-[#0D1C15]">
                Built to bridge what happens on the whiteboard with what appears on the exam.
            </h1>
            <p className="text-lg text-[#0D1C15]/75 leading-relaxed">
                At large universities, a single course is split across up to nine classroom sections. Different sections
                get different worked examples, board derivations, and exam warnings—yet students end up taking the same
                assessment with fragmented notebooks.
            </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {[
                { title: 'Source-Grounded AI', desc: 'We distinguish official reference textbooks, professor board work, student contributions, and AI explanations—and flag unreadable content instead of guessing.' },
                { title: 'Consent-First Sharing', desc: 'Every workspace starts strictly private. Notes only enter the Nine-Section Vault when a student explicitly grants permission.' },
                { title: 'Institutional Ready', desc: 'Designed from day one for university departments, faculty oversight, content moderation, and privacy compliance.' },
            ].map((item) => (
                <div key={item.title} className="bg-white rounded-2xl border border-[#0D1C15]/10 p-6 space-y-2">
                    <h2 className="text-base font-extrabold text-[#0D1C15]">{item.title}</h2>
                    <p className="text-sm text-[#0D1C15]/75 leading-relaxed">{item.desc}</p>
                </div>
            ))}
        </div>

        <div className="flex flex-wrap gap-3">
            <button type="button" onClick={() => onOpenAuth('signup')} className="px-6 py-3 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold">
                Create Free Student Account
            </button>
            <button type="button" onClick={() => onNavigate('/contact')} className="px-6 py-3 rounded-xl bg-white border border-[#0D1C15]/15 text-sm font-semibold">
                Talk to Our Team
            </button>
        </div>
    </div>
);

// =============================================================================
// CONTACT PAGE (Backed by POST /api/lectra/public/contact)
// =============================================================================
export const PublicContactPage: React.FC = () => {
    const [name, setName] = useState('');
    const [email, setEmail] = useState('');
    const [organization, setOrganization] = useState('');
    const [inquiryType, setInquiryType] = useState<'general' | 'institution' | 'support' | 'privacy' | 'copyright'>('general');
    const [message, setMessage] = useState('');
    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [submittedId, setSubmittedId] = useState<string | null>(null);

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setError(null);
        setSubmitting(true);
        try {
            const res = await lectraApi.submitContactInquiry({
                name,
                email,
                organization: organization || undefined,
                inquiry_type: inquiryType,
                message,
            });
            setSubmittedId(res.inquiry_id);
            setName('');
            setEmail('');
            setOrganization('');
            setMessage('');
        } catch (err: any) {
            setError(err?.response?.data?.detail || 'Could not submit inquiry. Please verify your details and try again.');
        } finally {
            setSubmitting(false);
        }
    };

    return (
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 grid grid-cols-1 lg:grid-cols-12 gap-10">
            <div className="lg:col-span-5 space-y-5">
                <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">Contact LECTRA</span>
                <h1 className="text-4xl font-extrabold tracking-tight text-[#0D1C15]">
                    Student support &amp; university partnerships.
                </h1>
                <p className="text-sm text-[#0D1C15]/75 leading-relaxed">
                    Reach out for campus-wide Institutional deployments, student help, privacy/GDPR requests, or academic
                    copyright inquiries. Every submission is logged and tracked with a confirmation ID.
                </p>
                <div className="bg-white rounded-2xl border border-[#0D1C15]/10 p-5 space-y-2 text-sm">
                    <div className="flex items-center gap-2 font-bold text-[#0D1C15]">
                        <Mail className="w-4 h-4 text-[#0D9467]" aria-hidden="true" />
                        Direct Channels
                    </div>
                    <p className="text-xs text-[#0D1C15]/70">Support: support@lectra.edu</p>
                    <p className="text-xs text-[#0D1C15]/70">Institutions: campus@lectra.edu</p>
                    <p className="text-xs text-[#0D1C15]/70">Privacy &amp; Copyright: legal@lectra.edu</p>
                </div>
            </div>

            <div className="lg:col-span-7 bg-white rounded-2xl border border-[#0D1C15]/10 p-6 sm:p-8 shadow-sm">
                {submittedId ? (
                    <div className="py-8 text-center space-y-4">
                        <CheckCircle2 className="w-12 h-12 text-[#0D9467] mx-auto" aria-hidden="true" />
                        <h2 className="text-2xl font-extrabold text-[#0D1C15]">Inquiry Received</h2>
                        <p className="text-sm text-[#0D1C15]/75">
                            Thank you for contacting LECTRA. Your reference ID is{' '}
                            <code className="px-2 py-0.5 rounded bg-[#EDF2EC] font-mono font-bold text-[#0D9467]">{submittedId}</code>.
                        </p>
                        <button
                            type="button"
                            onClick={() => setSubmittedId(null)}
                            className="px-5 py-2.5 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold"
                        >
                            Send Another Message
                        </button>
                    </div>
                ) : (
                    <form onSubmit={handleSubmit} className="space-y-4">
                        {error && (
                            <div role="alert" className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-red-700">
                                {error}
                            </div>
                        )}
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label htmlFor="contact-name" className="block text-xs font-bold text-[#0D1C15] mb-1.5">Full Name</label>
                                <input id="contact-name" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 bg-[#F7F5F0]/50 text-sm focus:outline-none focus:ring-2 focus:ring-[#0D9467]" placeholder="Priya Nair" />
                            </div>
                            <div>
                                <label htmlFor="contact-email" className="block text-xs font-bold text-[#0D1C15] mb-1.5">Email Address</label>
                                <input id="contact-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 bg-[#F7F5F0]/50 text-sm focus:outline-none focus:ring-2 focus:ring-[#0D9467]" placeholder="priya@university.edu" />
                            </div>
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                            <div>
                                <label htmlFor="contact-org" className="block text-xs font-bold text-[#0D1C15] mb-1.5">University / Organization</label>
                                <input id="contact-org" value={organization} onChange={(e) => setOrganization(e.target.value)} className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 bg-[#F7F5F0]/50 text-sm focus:outline-none focus:ring-2 focus:ring-[#0D9467]" placeholder="Optional" />
                            </div>
                            <div>
                                <label htmlFor="contact-type" className="block text-xs font-bold text-[#0D1C15] mb-1.5">Topic</label>
                                <select id="contact-type" value={inquiryType} onChange={(e) => setInquiryType(e.target.value as any)} className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 bg-[#F7F5F0]/50 text-sm focus:outline-none focus:ring-2 focus:ring-[#0D9467]">
                                    <option value="general">General Question</option>
                                    <option value="institution">Institutional Plan / Campus Pilot</option>
                                    <option value="support">Technical Support</option>
                                    <option value="privacy">Privacy / Data Request</option>
                                    <option value="copyright">Academic Copyright / DMCA</option>
                                </select>
                            </div>
                        </div>
                        <div>
                            <label htmlFor="contact-msg" className="block text-xs font-bold text-[#0D1C15] mb-1.5">Message</label>
                            <textarea id="contact-msg" required minLength={10} rows={5} value={message} onChange={(e) => setMessage(e.target.value)} className="w-full px-3.5 py-2.5 rounded-xl border border-[#0D1C15]/15 bg-[#F7F5F0]/50 text-sm focus:outline-none focus:ring-2 focus:ring-[#0D9467]" placeholder="Tell us about your course, question, or request..." />
                        </div>
                        <button type="submit" disabled={submitting} className="w-full py-3 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white font-bold text-sm transition-colors disabled:opacity-60">
                            {submitting ? 'Submitting...' : 'Send Message'}
                        </button>
                    </form>
                )}
            </div>
        </div>
    );
};

// =============================================================================
// FAQ PAGE
// =============================================================================
const FAQ_ITEMS = [
    { q: 'Are my uploaded whiteboard photos and notes private by default?', a: 'Yes. Every uploaded source and generated Master Note starts strictly private to your account. Other students can only see a note if you explicitly grant sharing consent and choose a Section Vault visibility scope.' },
    { q: 'Does LECTRA fabricate professor statements when a whiteboard is blurry?', a: 'No. LECTRA explicitly separates Official References, Professor Classroom Explanations, Student Contributions, and AI-Generated Explanations, and flags low-confidence or unreadable regions for manual verification.' },
    { q: 'How does the Nine-Section Vault work?', a: 'University courses often span Sections A through I. Students who opt in to share approved notes make them searchable by university, course, semester, subject, chapter, and professor, and can compare explanations across sections side-by-side.' },
    { q: 'Can I edit Master Notes and undo changes later?', a: 'Yes. Master Notes support inline editing, auto-version snapshots on every edit, a full Version History panel, and one-click restore to any prior revision.' },
    { q: 'Which file formats can I upload and export?', a: 'You can upload JPG, JPEG, PNG, WEBP, PDF, PPT, and PPTX files (up to 50 MB each, magic-byte validated). You can export Master Notes as Markdown, printable/binary PDF, and Word DOCX.' },
    { q: 'How do I export my data or delete my account?', a: 'Open Settings inside your LECTRA account to download a complete JSON archive of your data or permanently delete your account and associated personal records.' },
];

export const PublicFAQPage: React.FC<PublicInfoPageProps> = ({ onNavigate }) => (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-10">
        <div className="space-y-3">
            <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">Frequently Asked Questions</span>
            <h1 className="text-4xl font-extrabold tracking-tight text-[#0D1C15]">Clear answers for students &amp; faculty.</h1>
        </div>
        <div className="space-y-3">
            {FAQ_ITEMS.map((item) => (
                <details key={item.q} className="group bg-white rounded-2xl border border-[#0D1C15]/10 p-5 open:border-[#0D9467]/40">
                    <summary className="cursor-pointer list-none flex items-center justify-between gap-4 font-bold text-base text-[#0D1C15]">
                        <span>{item.q}</span>
                        <span className="text-[#0D9467] font-mono text-lg group-open:rotate-45 transition-transform">+</span>
                    </summary>
                    <p className="mt-3 text-sm text-[#0D1C15]/75 leading-relaxed">{item.a}</p>
                </details>
            ))}
        </div>
        <div className="pt-2 text-sm text-[#0D1C15]/75">
            Still need help? Visit the{' '}
            <button type="button" onClick={() => onNavigate('/help')} className="font-bold text-[#0D9467] underline">Help Center</button>{' '}
            or{' '}
            <button type="button" onClick={() => onNavigate('/contact')} className="font-bold text-[#0D9467] underline">contact us</button>.
        </div>
    </div>
);

// =============================================================================
// HELP CENTER
// =============================================================================
export const PublicHelpCenterPage: React.FC<PublicInfoPageProps> = ({ onNavigate }) => {
    const [query, setQuery] = useState('');
    const guides = [
        { category: 'Getting Started', title: 'Complete your 1-step academic onboarding', body: 'Select your university, degree program, semester, enrolled subjects, and classroom section (A–I) right after signup so your dashboard and vault filters align automatically.' },
        { category: 'AI Notes Studio', title: 'Best practices for whiteboard photographs', body: 'Capture the board straight-on with minimal glare. Pair at least one official reference PDF or slide deck so LECTRA can cross-check equations and flag discrepancies.' },
        { category: 'Section Vault', title: 'Sharing notes with explicit consent', body: 'Open any Master Note and click Share to Vault. Confirm explicit sharing consent and select whether to share with selected sections, your course, or all nine sections.' },
        { category: 'Study Studio', title: 'Using flashcards, timed quizzes & rubric grading', body: 'Generate a Study Kit from any Master Note to practice grounded MCQs, track flashcard mastery, and receive formative rubric feedback on short answers.' },
        { category: 'Billing & Quotas', title: 'Monitoring monthly AI allowance', body: 'View real-time note generation, upload, storage, and study kit usage inside Settings -> Billing & Usage.' },
        { category: 'Privacy & Security', title: 'Exporting data or deleting your account', body: 'Download a machine-readable JSON archive of all your workspaces and notes, or permanently delete your account from Settings -> Privacy & Data.' },
    ];
    const filtered = guides.filter((g) => !query.trim() || `${g.category} ${g.title} ${g.body}`.toLowerCase().includes(query.toLowerCase()));

    return (
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-10">
            <div className="space-y-4">
                <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">Help Center</span>
                <h1 className="text-4xl font-extrabold tracking-tight text-[#0D1C15]">How can we help you study better?</h1>
                <div className="relative max-w-xl">
                    <Search className="w-4 h-4 text-[#0D1C15]/50 absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
                    <label htmlFor="help-search" className="sr-only">Search help articles</label>
                    <input
                        id="help-search"
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        placeholder="Search onboarding, OCR, vault permissions, billing..."
                        className="w-full pl-10 pr-4 py-3 rounded-xl bg-white border border-[#0D1C15]/15 text-sm focus:outline-none focus:ring-2 focus:ring-[#0D9467]"
                    />
                </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                {filtered.map((g) => (
                    <article key={g.title} className="bg-white rounded-2xl border border-[#0D1C15]/10 p-6 space-y-2">
                        <span className="text-[11px] font-bold uppercase tracking-wider text-[#0D9467]">{g.category}</span>
                        <h2 className="text-lg font-extrabold text-[#0D1C15]">{g.title}</h2>
                        <p className="text-sm text-[#0D1C15]/75 leading-relaxed">{g.body}</p>
                    </article>
                ))}
                {filtered.length === 0 && (
                    <div className="md:col-span-2 bg-white rounded-2xl border border-[#0D1C15]/10 p-10 text-center space-y-2">
                        <HelpCircle className="w-8 h-8 text-[#0D9467] mx-auto" aria-hidden="true" />
                        <p className="text-sm font-bold text-[#0D1C15]">No matching articles found.</p>
                        <button type="button" onClick={() => onNavigate('/contact')} className="text-sm font-semibold text-[#0D9467] underline">
                            Contact Support Directly
                        </button>
                    </div>
                )}
            </div>
        </div>
    );
};

// =============================================================================
// LEGAL & COMPLIANCE PAGES (Privacy, Terms, Cookies, Copyright, Account Deletion)
// =============================================================================
export const PublicLegalPage: React.FC<{
    kind: 'privacy' | 'terms' | 'cookies' | 'copyright' | 'account-deletion';
    isAuthenticated: boolean;
    onNavigate: (path: string) => void;
    onOpenAuth: (mode: 'login' | 'signup') => void;
}> = ({ kind, isAuthenticated, onNavigate, onOpenAuth }) => {
    const contentMap = {
        privacy: {
            badge: 'Privacy Policy',
            title: 'Privacy Policy & Student Data Protection',
            updated: 'Effective December 8, 2026',
            sections: [
                { h: '1. Data We Collect', p: 'We collect account information you provide (name, university email, course, semester, classroom section A–I), uploaded academic materials, generated notes, study progress, and usage metrics required to enforce plan quotas.' },
                { h: '2. Private-by-Default Isolation', p: 'All student uploads and workspaces are private by default and protected by Row-Level Security (RLS) and time-limited signed file URLs. Nothing is shared with peers without your explicit affirmative consent.' },
                { h: '3. AI Processing & Third-Party Subprocessors', p: 'When configured with external AI providers (such as OpenAI or Google Gemini), uploaded images and text snippets are processed solely to generate your requested notes and study kits. We never sell student personal data.' },
                { h: '4. Your Rights (Access, Export, Deletion)', p: 'You may download a full JSON copy of your personal and academic data or permanently delete your account at any time from Settings. Institutional deployments are reviewed against applicable educational privacy regulations (including FERPA/GDPR) prior to campus rollout.' },
            ],
        },
        terms: {
            badge: 'Terms of Service',
            title: 'Terms of Service',
            updated: 'Effective December 8, 2026',
            sections: [
                { h: '1. Academic Purpose', p: 'LECTRA is an academic study and collaboration platform. Generated notes, study kits, and rubric evaluations are study aids and do not replace official university instruction or grading.' },
                { h: '2. Account Security & Acceptable Use', p: 'You are responsible for safeguarding your credentials and ensuring you have the right to upload materials. Automated scraping, credential sharing, or bypassing rate/quota controls is prohibited.' },
                { h: '3. Subscriptions & Billing', p: 'Paid tiers operate on monthly recurring billing with configurable usage limits. You may cancel or downgrade at any time from Billing Settings.' },
                { h: '4. Moderation & Enforcement', p: 'Community-shared Vault notes are subject to peer reporting and institutional moderation to maintain academic accuracy and policy compliance.' },
            ],
        },
        cookies: {
            badge: 'Cookie Policy',
            title: 'Cookie & Session Storage Policy',
            updated: 'Effective December 8, 2026',
            sections: [
                { h: '1. Strictly Necessary Authentication Cookies', p: 'LECTRA uses an HttpOnly, SameSite=Lax refresh session cookie (lectra_refresh_token) and a double-submit CSRF protection cookie (lectra_csrf_token) to secure authentication and file downloads.' },
                { h: '2. Functional Preferences', p: 'We store lightweight local preferences (such as active theme and workspace UI state) so your study environment stays consistent across visits.' },
                { h: '3. No Third-Party Ad Trackers', p: 'LECTRA does not embed third-party behavioral advertising cookies or cross-site ad trackers.' },
            ],
        },
        copyright: {
            badge: 'Academic Content & Copyright Policy',
            title: 'Academic Integrity, Copyright & Takedown Policy',
            updated: 'Effective December 8, 2026',
            sections: [
                { h: '1. Respecting Faculty & Publisher Rights', p: 'Students may upload classroom photos and licensed course materials for personal study. Do not publicly distribute copyrighted textbooks or restricted exam papers without authorization.' },
                { h: '2. Explicit Consent & Attribution', p: 'Shared Section Vault notes must include contributor attribution and accurate source citations distinguishing official references from classroom notes.' },
                { h: '3. Reporting & Takedown Requests', p: 'Faculty, publishers, or students can report unauthorized or inaccurate content directly inside the Section Vault or via our Contact page (select "Academic Copyright / DMCA"). Verified institutional moderators can promptly remove flagged content.' },
            ],
        },
        'account-deletion': {
            badge: 'Account & Data Deletion',
            title: 'How to Delete Your LECTRA Account & Personal Data',
            updated: 'Effective December 8, 2026',
            sections: [
                { h: '1. Instant Self-Service Deletion', p: 'Sign in to LECTRA, navigate to Settings -> Privacy & Account Deletion, optionally export your personal data archive first, confirm your email address, and permanently delete your account.' },
                { h: '2. What Gets Deleted', p: 'Deleting your account revokes all active sessions immediately and deletes your profile, private workspaces, uploaded sources, private master notes, study progress, chat conversations, saved collections, and notifications.' },
                { h: '3. Legitimate Retention', p: 'Minimal anonymized audit/billing records may be retained where legally required for accounting, fraud prevention, or security compliance.' },
            ],
        },
    }[kind];

    return (
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-10">
            <div className="space-y-3 border-b border-[#0D1C15]/10 pb-8">
                <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-widest text-[#0D9467]">
                    <Shield className="w-3.5 h-3.5" aria-hidden="true" />
                    {contentMap.badge}
                </span>
                <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-[#0D1C15]">{contentMap.title}</h1>
                <p className="text-xs font-medium text-[#0D1C15]/55">{contentMap.updated}</p>
            </div>

            <div className="space-y-6">
                {contentMap.sections.map((s) => (
                    <section key={s.h} className="bg-white rounded-2xl border border-[#0D1C15]/10 p-6 space-y-2">
                        <h2 className="text-lg font-extrabold text-[#0D1C15]">{s.h}</h2>
                        <p className="text-sm text-[#0D1C15]/80 leading-relaxed">{s.p}</p>
                    </section>
                ))}
            </div>

            {kind === 'account-deletion' && (
                <div className="bg-[#EDF2EC] rounded-2xl border border-[#0D9467]/20 p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                    <div className="flex items-start gap-3">
                        <Trash2 className="w-5 h-5 text-[#0D9467] shrink-0 mt-0.5" aria-hidden="true" />
                        <p className="text-sm text-[#0D1C15]">
                            Ready to export your data or permanently delete your account?
                        </p>
                    </div>
                    {isAuthenticated ? (
                        <button type="button" onClick={() => onNavigate('/app/settings')} className="px-5 py-2.5 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold">
                            Go to Account Settings
                        </button>
                    ) : (
                        <button type="button" onClick={() => onOpenAuth('login')} className="px-5 py-2.5 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold">
                            Sign In to Manage Account
                        </button>
                    )}
                </div>
            )}
        </div>
    );
};
