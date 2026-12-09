import React, { useEffect, useState } from 'react';
import {
    ArrowRight,
    BookOpen,
    Camera,
    Check,
    CheckCircle2,
    Cpu,
    FileText,
    GitCompare,
    GraduationCap,
    Layers,
    Lock,
    MessageSquare,
    Network,
    ShieldCheck,
    Sparkles,
    TrendingUp,
    UploadCloud,
} from 'lucide-react';
import { lectraApi } from '../../services/lectraApi';
import { PlanQuotaConfig, PublicPlatformStats } from '../../types/lectra';

interface PublicPageProps {
    onNavigate: (path: string) => void;
    onOpenAuth: (mode: 'login' | 'signup') => void;
}

const DEFAULT_PLANS: PlanQuotaConfig[] = [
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
    {
        plan: 'institution',
        display_name: 'Institution',
        price_monthly_usd: 299,
        price_monthly_inr: 19999,
        monthly_note_generations: 5000,
        monthly_uploads: 10000,
        storage_limit_mb: 51200,
        monthly_ai_tokens: 25000000,
        monthly_study_kits: 5000,
        cross_section_comparison: true,
        export_formats: ['markdown', 'pdf', 'docx'],
        institution_admin: true,
    },
];

// =============================================================================
// 1. HOMEPAGE
// =============================================================================
export const PublicHomePage: React.FC<PublicPageProps> = ({ onNavigate, onOpenAuth }) => {
    const [activeMockTab, setActiveMockTab] = useState<'studio' | 'notes' | 'vault' | 'study'>('notes');
    const [activeStep, setActiveStep] = useState(0);
    const [stats, setStats] = useState<PublicPlatformStats | null>(null);

    useEffect(() => {
        lectraApi.getPublicStats().then(setStats).catch(() => {});
    }, []);

    useEffect(() => {
        const prefersReduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
        if (prefersReduced) return;
        const timer = window.setInterval(() => {
            setActiveStep((prev) => (prev + 1) % 6);
        }, 3200);
        return () => window.clearInterval(timer);
    }, []);

    const workflowSteps = [
        { num: '01', title: 'Capture Whiteboard', desc: 'Snap classroom boards or handwritten derivations' },
        { num: '02', title: 'Upload References', desc: 'Attach official syllabus PDFs & professor slides' },
        { num: '03', title: 'Contextual Merging', desc: 'Align lecture emphasis with textbook rigor' },
        { num: '04', title: 'Master Notes', desc: '14-section notes with source attribution & diagrams' },
        { num: '05', title: 'Nine-Section Vault', desc: 'Compare approved notes across Sections A–I' },
        { num: '06', title: 'Study Studio', desc: 'MCQs, flashcards, timed exams & progress analytics' },
    ];

    return (
        <div>
            {/* Hero Section */}
            <section className="relative overflow-hidden border-b border-[#0D1C15]/10">
                <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 pb-20 lg:pt-24 lg:pb-28">
                    <div className="max-w-4xl mx-auto text-center space-y-6">
                        <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-[#EDF2EC] border border-[#0D9467]/20 text-xs font-bold tracking-wide text-[#0D9467]">
                            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                            ONE CLASSROOM · NINE SECTIONS · ONE MASTER NOTEBOOK
                        </div>

                        <h1 className="text-4xl sm:text-5xl lg:text-6xl font-extrabold tracking-tight text-[#0D1C15] leading-[1.08]">
                            Your Classroom Has Nine Sections.{' '}
                            <span className="text-[#0D9467]">Your Notes Should Have Them All.</span>
                        </h1>

                        <p className="text-lg sm:text-xl text-[#0D1C15]/75 max-w-2xl mx-auto leading-relaxed">
                            LECTRA brings together classroom explanations, official study materials, and AI-powered
                            learning tools to create one intelligent academic workspace.
                        </p>

                        <div className="pt-2 flex flex-col sm:flex-row items-center justify-center gap-3.5">
                            <button
                                type="button"
                                onClick={() => onOpenAuth('signup')}
                                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-7 py-3.5 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white font-semibold text-base shadow-md transition-colors"
                            >
                                Get Started Free
                                <ArrowRight className="w-4 h-4 text-[#00E599]" aria-hidden="true" />
                            </button>
                            <button
                                type="button"
                                onClick={() => onNavigate('/how-it-works')}
                                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-7 py-3.5 rounded-xl bg-white hover:bg-[#EDF2EC] text-[#0D1C15] font-semibold text-base border border-[#0D1C15]/15 transition-colors"
                            >
                                Explore How It Works
                            </button>
                        </div>

                        {/* Live Trust & Platform Counters */}
                        <div className="pt-6 grid grid-cols-2 sm:grid-cols-4 gap-3 max-w-2xl mx-auto">
                            {[
                                { label: 'Classroom Sections', value: 'A – I (9)' },
                                { label: 'Active Subjects', value: stats ? `${stats.subjects_count}+` : 'Multi-Course' },
                                { label: 'Shared Vault Notes', value: stats ? `${stats.shared_notes_count}` : 'Consent-Gated' },
                                { label: 'Source Attribution', value: '4-Tier Grounded' },
                            ].map((m) => (
                                <div key={m.label} className="bg-white/80 border border-[#0D1C15]/10 rounded-xl px-4 py-3 text-center">
                                    <div className="text-lg font-extrabold text-[#0D1C15]">{m.value}</div>
                                    <div className="text-[11px] font-medium text-[#0D1C15]/60">{m.label}</div>
                                </div>
                            ))}
                        </div>
                    </div>

                    {/* Interactive Product Mockup */}
                    <div className="mt-14 max-w-6xl mx-auto">
                        <div className="rounded-2xl bg-[#0D1C15] p-2 sm:p-3 shadow-2xl border border-[#0D1C15]/20">
                            {/* Window Chrome + Interactive Preview Switcher */}
                            <div className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5 border-b border-white/10">
                                <div className="flex items-center gap-2">
                                    <span className="w-2.5 h-2.5 rounded-full bg-white/25" />
                                    <span className="w-2.5 h-2.5 rounded-full bg-white/25" />
                                    <span className="w-2.5 h-2.5 rounded-full bg-[#00E599]" />
                                    <span className="ml-2 text-xs font-mono text-white/60">app.lectra.edu/workspace</span>
                                </div>
                                <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Product preview tabs">
                                    {[
                                        { id: 'notes' as const, label: 'Master Notes' },
                                        { id: 'studio' as const, label: '10-Stage Studio' },
                                        { id: 'vault' as const, label: 'Nine-Section Vault' },
                                        { id: 'study' as const, label: 'Study Studio' },
                                    ].map((t) => (
                                        <button
                                            key={t.id}
                                            type="button"
                                            role="tab"
                                            aria-selected={activeMockTab === t.id}
                                            onClick={() => setActiveMockTab(t.id)}
                                            className={`px-3 py-1 rounded-lg text-xs font-semibold transition-colors ${
                                                activeMockTab === t.id
                                                    ? 'bg-[#00E599] text-[#0D1C15]'
                                                    : 'bg-white/10 text-white/75 hover:bg-white/15'
                                            }`}
                                        >
                                            {t.label}
                                        </button>
                                    ))}
                                </div>
                            </div>

                            {/* Mockup Body */}
                            <div className="bg-[#F7F5F0] rounded-xl p-5 sm:p-7 text-[#0D1C15] min-h-[340px]">
                                {activeMockTab === 'notes' && (
                                    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                                        <div className="lg:col-span-3 bg-white rounded-xl border border-[#0D1C15]/10 p-4 space-y-2">
                                            <div className="text-[11px] font-bold uppercase tracking-wider text-[#0D9467]">Chapter Outline</div>
                                            {['1. Chapter Overview', '2. Learning Objectives', '3. Core Derivations', '4. Key Definitions', '5. Governing Formulas', '6. Smart Diagrams', '7. Exam Priority & Sources'].map((s, idx) => (
                                                <div key={s} className={`text-xs px-2.5 py-1.5 rounded-lg font-medium ${idx === 2 ? 'bg-[#EDF2EC] text-[#0D1C15] font-bold' : 'text-[#0D1C15]/70'}`}>
                                                    {s}
                                                </div>
                                            ))}
                                        </div>
                                        <div className="lg:col-span-6 bg-white rounded-xl border border-[#0D1C15]/10 p-5 space-y-4">
                                            <div className="flex flex-wrap items-center justify-between gap-2">
                                                <span className="px-2.5 py-0.5 rounded-full bg-[#EDF2EC] text-[#0D9467] text-[11px] font-bold">CS-244 · Section A · v3</span>
                                                <span className="text-[11px] font-semibold text-[#0D1C15]/60">PDF · DOCX · Markdown</span>
                                            </div>
                                            <h3 className="text-lg font-extrabold text-[#0D1C15]">Chapter 4: Distributed Consensus &amp; Quorum Intersection</h3>
                                            <div className="grid grid-cols-2 gap-2 text-[11px]">
                                                <div className="p-2.5 rounded-lg bg-[#EDF2EC] border border-[#0D9467]/20">
                                                    <span className="font-bold text-[#0D9467] block">Official Reference</span>
                                                    Formal safety invariant from textbook §5.2
                                                </div>
                                                <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200">
                                                    <span className="font-bold text-amber-800 block">Professor Classroom Note</span>
                                                    Whiteboard quorum proof &amp; midterm edge cases
                                                </div>
                                            </div>
                                            <div className="p-3 rounded-lg bg-[#0D1C15] text-[#00E599] font-mono text-xs">
                                                Q = floor(N / 2) + 1  |  For all Q1, Q2 in Q: |Q1 ∩ Q2| &gt;= 1
                                            </div>
                                            <p className="text-xs text-[#0D1C15]/75 leading-relaxed">
                                                Uncertain handwriting tokens are explicitly flagged for student verification rather than fabricated.
                                            </p>
                                        </div>
                                        <div className="lg:col-span-3 bg-white rounded-xl border border-[#0D1C15]/10 p-4 flex flex-col justify-between space-y-3">
                                            <div>
                                                <div className="text-[11px] font-bold uppercase tracking-wider text-[#0D9467] mb-2">AI Academic Assistant</div>
                                                <div className="p-2.5 rounded-lg bg-[#F7F5F0] text-xs text-[#0D1C15]/80 mb-2">
                                                    &ldquo;Why must two quorums intersect?&rdquo;
                                                </div>
                                                <div className="p-2.5 rounded-lg bg-[#EDF2EC] text-xs text-[#0D1C15] leading-relaxed">
                                                    At least one overlapping node guarantees any new leader sees the latest committed term.
                                                    <span className="block mt-1 text-[10px] font-bold text-[#0D9467]">Cited: Whiteboard Panel 2 + Ref PDF p.14</span>
                                                </div>
                                            </div>
                                            <div className="text-[11px] text-[#0D1C15]/50 border-t border-[#0D1C15]/10 pt-2">
                                                Grounded strictly in your chapter sources
                                            </div>
                                        </div>
                                    </div>
                                )}

                                {activeMockTab === 'studio' && (
                                    <div className="space-y-4">
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                            <h3 className="text-base font-extrabold">10-Stage Multimodal Synthesis Pipeline</h3>
                                            <span className="px-2.5 py-1 rounded-full bg-[#EDF2EC] text-[#0D9467] text-xs font-bold">JPG · PNG · WEBP · PDF · PPTX</span>
                                        </div>
                                        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                                            {['1. Upload & Magic-Byte Check', '2. Board Crop & Denoise', '3. OCR & Equations', '4. PDF/PPTX Extraction', '5. Professor Style Map', '6. Context Merging', '7. 14-Section Synthesis', '8. SVG & Mermaid Diagrams', '9. Uncertainty Audit', '10. Versioned Save'].map((stage) => (
                                                <div key={stage} className="bg-white rounded-xl border border-[#0D1C15]/10 p-3 flex items-start gap-2">
                                                    <CheckCircle2 className="w-4 h-4 text-[#0D9467] shrink-0 mt-0.5" aria-hidden="true" />
                                                    <span className="text-xs font-semibold leading-snug">{stage}</span>
                                                </div>
                                            ))}
                                        </div>
                                    </div>
                                )}

                                {activeMockTab === 'vault' && (
                                    <div className="space-y-4">
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                            <h3 className="text-base font-extrabold">Nine-Section Academic Vault (Sections A – I)</h3>
                                            <span className="text-xs font-semibold text-[#0D9467]">7-Dimension Cross-Section Comparison</span>
                                        </div>
                                        <div className="flex flex-wrap gap-1.5">
                                            {['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'].map((sec, idx) => (
                                                <span key={sec} className={`px-3 py-1 rounded-lg text-xs font-bold border ${idx === 0 || idx === 2 ? 'bg-[#0D1C15] text-[#00E599] border-[#0D1C15]' : 'bg-white text-[#0D1C15]/70 border-[#0D1C15]/15'}`}>
                                                    Section {sec}
                                                </span>
                                            ))}
                                        </div>
                                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                            <div className="bg-white rounded-xl border border-[#0D1C15]/10 p-4 space-y-1.5">
                                                <div className="flex justify-between text-xs font-bold">
                                                    <span>Section A · Dr. Aris Thorne</span>
                                                    <span className="text-[#0D9467]">Source Verified</span>
                                                </div>
                                                <p className="text-xs text-[#0D1C15]/75">Emphasized leader election split-vote timeout bounds and quorum intersection invariant proof.</p>
                                            </div>
                                            <div className="bg-white rounded-xl border border-[#0D1C15]/10 p-4 space-y-1.5">
                                                <div className="flex justify-between text-xs font-bold">
                                                    <span>Section C · Prof. Elena Vance</span>
                                                    <span className="text-[#0D9467]">Community Reviewed</span>
                                                </div>
                                                <p className="text-xs text-[#0D1C15]/75">Worked through a 5-node network partition walkthrough table and log compaction snapshots.</p>
                                            </div>
                                        </div>
                                    </div>
                                )}

                                {activeMockTab === 'study' && (
                                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                                        <div className="bg-white rounded-xl border border-[#0D1C15]/10 p-4 space-y-2">
                                            <span className="text-[11px] font-bold uppercase text-[#0D9467]">Grounded MCQs</span>
                                            <p className="text-xs font-bold">In a 9-node cluster, what is the minimum majority quorum?</p>
                                            <div className="space-y-1.5 text-xs">
                                                <div className="px-2.5 py-1.5 rounded-lg bg-[#EDF2EC] border border-[#0D9467] font-semibold">5 nodes — Correct (floor(9/2)+1)</div>
                                                <div className="px-2.5 py-1.5 rounded-lg bg-[#F7F5F0] text-[#0D1C15]/60">4 nodes</div>
                                            </div>
                                        </div>
                                        <div className="bg-white rounded-xl border border-[#0D1C15]/10 p-4 space-y-2">
                                            <span className="text-[11px] font-bold uppercase text-[#0D9467]">3D Flip Flashcards</span>
                                            <p className="text-xs text-[#0D1C15]/75">Track Mastered vs Needs Review per deck with persisted progress across sessions.</p>
                                            <div className="h-2 rounded-full bg-[#EDF2EC] overflow-hidden">
                                                <div className="h-full w-3/4 bg-[#0D9467]" />
                                            </div>
                                            <span className="text-[11px] font-semibold text-[#0D9467]">Mastery tracking persisted</span>
                                        </div>
                                        <div className="bg-white rounded-xl border border-[#0D1C15]/10 p-4 space-y-2">
                                            <span className="text-[11px] font-bold uppercase text-[#0D9467]">Timed Exam &amp; Rubric Eval</span>
                                            <p className="text-xs text-[#0D1C15]/75">Timed exam countdown, short-answer rubric evaluation, and printable revision sheets.</p>
                                        </div>
                                    </div>
                                )}
                            </div>
                        </div>
                    </div>
                </div>
            </section>

            {/* Animated 6-Step Academic Workflow */}
            <section className="py-20 bg-white border-b border-[#0D1C15]/10">
                <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
                    <div className="max-w-2xl mb-12">
                        <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">End-to-End Academic Flow</span>
                        <h2 className="mt-2 text-3xl sm:text-4xl font-extrabold tracking-tight text-[#0D1C15]">
                            From messy classroom whiteboard to exam-ready mastery in six steps.
                        </h2>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
                        {workflowSteps.map((step, idx) => {
                            const highlighted = activeStep === idx;
                            return (
                                <button
                                    key={step.num}
                                    type="button"
                                    onClick={() => setActiveStep(idx)}
                                    className={`text-left rounded-2xl p-6 border transition-all ${
                                        highlighted
                                            ? 'bg-[#0D1C15] text-white border-[#0D1C15] shadow-lg'
                                            : 'bg-[#F7F5F0] text-[#0D1C15] border-[#0D1C15]/10 hover:border-[#0D9467]/40'
                                    }`}
                                >
                                    <span className={`text-xs font-mono font-bold ${highlighted ? 'text-[#00E599]' : 'text-[#0D9467]'}`}>
                                        STEP {step.num}
                                    </span>
                                    <h3 className="mt-2 text-lg font-bold">{step.title}</h3>
                                    <p className={`mt-1.5 text-sm leading-relaxed ${highlighted ? 'text-white/80' : 'text-[#0D1C15]/70'}`}>
                                        {step.desc}
                                    </p>
                                </button>
                            );
                        })}
                    </div>
                </div>
            </section>

            {/* Trust & CTA Banner */}
            <section className="py-20 bg-[#F7F5F0]">
                <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
                    <div className="rounded-3xl bg-[#0D1C15] text-white p-8 sm:p-14 text-center space-y-6 shadow-xl">
                        <h2 className="text-3xl sm:text-4xl font-extrabold tracking-tight">
                            Ready to unify every section of your course?
                        </h2>
                        <p className="text-white/75 max-w-2xl mx-auto text-base sm:text-lg">
                            Start free with full access to private workspaces, 10-stage note synthesis, version history,
                            and consent-based cross-section sharing.
                        </p>
                        <div className="flex flex-col sm:flex-row justify-center gap-3 pt-2">
                            <button
                                type="button"
                                onClick={() => onOpenAuth('signup')}
                                className="px-7 py-3.5 rounded-xl bg-[#00E599] hover:bg-[#0D9467] text-[#0D1C15] hover:text-white font-bold text-sm transition-colors"
                            >
                                Get Started Free
                            </button>
                            <button
                                type="button"
                                onClick={() => onNavigate('/pricing')}
                                className="px-7 py-3.5 rounded-xl bg-white/10 hover:bg-white/15 text-white font-semibold text-sm border border-white/15 transition-colors"
                            >
                                View Student &amp; Institution Plans
                            </button>
                        </div>
                    </div>
                </div>
            </section>
        </div>
    );
};

// =============================================================================
// 2. HOW IT WORKS PAGE
// =============================================================================
export const PublicHowItWorksPage: React.FC<PublicPageProps> = ({ onNavigate, onOpenAuth }) => {
    const steps = [
        {
            number: '01',
            icon: Camera,
            title: 'Capture your professor’s whiteboard',
            summary: 'Photograph whiteboards, blackboards, or handwritten lecture derivations in JPG, PNG, or WEBP.',
            visual: ['EXIF auto-orientation & border crop', 'Glare reduction & contrast enhancement', 'Handwriting & equation extraction with confidence scores'],
        },
        {
            number: '02',
            icon: UploadCloud,
            title: 'Upload official reference materials',
            summary: 'Attach official syllabus PDFs, textbook chapters, and professor PowerPoint slides (PPT/PPTX).',
            visual: ['Slide bullet, table & speaker note extraction', 'Magic-byte file security validation', 'Encrypted private bucket storage with expiring signed URLs'],
        },
        {
            number: '03',
            icon: Cpu,
            title: 'Let LECTRA understand and merge the information',
            summary: 'The 10-stage pipeline separates official reference truth, professor classroom emphasis, student notes, and AI explanations.',
            visual: ['Deduplicates textbook definitions', 'Flags classroom vs textbook conflicts', 'Marks unreadable handwriting for manual review — never fabricates quotes'],
        },
        {
            number: '04',
            icon: FileText,
            title: 'Generate comprehensive master notes',
            summary: 'Inspect, inline-edit, restore previous versions, ask source-cited questions, and export to PDF, DOCX, or Markdown.',
            visual: ['3-panel academic workspace with live TOC', 'Reconstructed SVG & Mermaid diagrams', 'Full version history & one-click rollback'],
        },
        {
            number: '05',
            icon: GitCompare,
            title: 'Explore notes from other sections',
            summary: 'With explicit author consent, browse Sections A through I and compare 7 pedagogical dimensions side-by-side.',
            visual: ['Filter by university, course, subject, chapter & professor', 'Duplicate warning before publishing', '3-tier trust badges & community moderation'],
        },
        {
            number: '06',
            icon: GraduationCap,
            title: 'Prepare using AI-generated study kits',
            summary: 'Turn any chapter into MCQs with explanations, 3D flashcards, timed exams, and rubric-graded practice answers.',
            visual: ['Instant incorrect-answer rationales', 'Persisted flashcard mastery tracking', 'Exam priority ranking & one-page cheat sheets'],
        },
    ];

    return (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-14">
            <div className="max-w-3xl space-y-4">
                <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">How LECTRA Works</span>
                <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-[#0D1C15]">
                    Six visual stages from lecture hall to exam readiness.
                </h1>
                <p className="text-lg text-[#0D1C15]/75">
                    Every stage preserves source provenance so you always know what came from the textbook, what your
                    professor emphasized in class, and what needs manual verification.
                </p>
            </div>

            <div className="space-y-6">
                {steps.map((s) => {
                    const Icon = s.icon;
                    return (
                        <article
                            key={s.number}
                            className="bg-white rounded-2xl border border-[#0D1C15]/10 p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center shadow-sm"
                        >
                            <div className="lg:col-span-7 space-y-3">
                                <div className="flex items-center gap-3">
                                    <div className="w-11 h-11 rounded-xl bg-[#0D1C15] text-[#00E599] flex items-center justify-center">
                                        <Icon className="w-5 h-5" aria-hidden="true" />
                                    </div>
                                    <span className="text-xs font-mono font-bold text-[#0D9467]">STAGE {s.number}</span>
                                </div>
                                <h2 className="text-2xl font-extrabold text-[#0D1C15]">{s.title}</h2>
                                <p className="text-sm sm:text-base text-[#0D1C15]/75 leading-relaxed">{s.summary}</p>
                            </div>
                            <div className="lg:col-span-5 bg-[#F7F5F0] rounded-xl p-5 border border-[#0D1C15]/10 space-y-2.5">
                                {s.visual.map((point) => (
                                    <div key={point} className="flex items-start gap-2.5 text-sm font-medium text-[#0D1C15]">
                                        <CheckCircle2 className="w-4 h-4 text-[#0D9467] shrink-0 mt-0.5" aria-hidden="true" />
                                        <span>{point}</span>
                                    </div>
                                ))}
                            </div>
                        </article>
                    );
                })}
            </div>

            <div className="flex flex-wrap gap-3 pt-4">
                <button
                    type="button"
                    onClick={() => onOpenAuth('signup')}
                    className="px-6 py-3 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white font-semibold text-sm transition-colors"
                >
                    Start Your First Workspace Free
                </button>
                <button
                    type="button"
                    onClick={() => onNavigate('/features')}
                    className="px-6 py-3 rounded-xl bg-white border border-[#0D1C15]/15 font-semibold text-sm text-[#0D1C15] hover:bg-[#EDF2EC]"
                >
                    Explore All Features
                </button>
            </div>
        </div>
    );
};

// =============================================================================
// 3. FEATURES PAGE
// =============================================================================
export const PublicFeaturesPage: React.FC<PublicPageProps> = ({ onOpenAuth, onNavigate }) => {
    const capabilities = [
        {
            icon: Cpu,
            title: 'AI Notes Studio',
            desc: 'Ingest multiple whiteboard images, handwritten pages, PDFs, and PPTX decks through a tracked 10-stage synthesis pipeline with retry support and explicit uncertainty flags.',
            tags: ['Multi-source upload', 'OCR preprocessing', '4-way attribution'],
        },
        {
            icon: BookOpen,
            title: 'Professor-Style Formatting',
            desc: 'Organizes chapter outlines, terminology dictionaries, and exam priority callouts using structural patterns from faculty reference materials—with transparent non-imitation disclaimers.',
            tags: ['Faculty dossiers', 'Terminology mapping', 'Exam focus callouts'],
        },
        {
            icon: Network,
            title: 'Smart Diagram Reconstruction',
            desc: 'Transforms messy board sketches into crisp vector SVG and editable Mermaid diagrams while retaining your original whiteboard photograph for verification.',
            tags: ['Sanitized SVG', 'Mermaid flowcharts', 'Original photo link'],
        },
        {
            icon: Layers,
            title: 'Nine-Section Vault (A–I)',
            desc: 'Browse consent-shared academic notes across all nine sections of a university course, filter by professor or chapter, bookmark to collections, and report inaccuracies.',
            tags: ['Explicit consent', 'Duplicate detection', '3-tier verification'],
        },
        {
            icon: MessageSquare,
            title: 'AI Academic Assistant',
            desc: 'Ask questions inside the Master Notes 3-panel workspace or multi-turn Notebook Chat and receive grounded explanations with direct citations to your lecture sources.',
            tags: ['Source citations', 'Multi-turn history', 'Follow-up suggestions'],
        },
        {
            icon: GraduationCap,
            title: 'Study Studio',
            desc: 'Generate grounded MCQs with instant explanations, 3D flip flashcards, timed practice examinations, free-form rubric grading, and printable revision sheets.',
            tags: ['Timed exams', '3D flashcards', 'Rubric evaluator'],
        },
        {
            icon: GitCompare,
            title: 'Cross-Section Comparison',
            desc: 'Compare topics covered, definitions, formulas, classroom examples, diagrams, and verbal emphasis across Sections A–I to catch insights taught in other lectures.',
            tags: ['7-dimension diff', 'Coverage gap spotting', 'Multi-section merge'],
        },
        {
            icon: TrendingUp,
            title: 'Academic Progress Tracking',
            desc: 'Monitor quiz score trends, flashcard mastery counts, course enrollments, version history, and monthly AI usage allowance from a live database-backed dashboard.',
            tags: ['Real DB analytics', 'Flashcard mastery', 'Quota transparency'],
        },
    ];

    return (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-12">
            <div className="max-w-3xl space-y-4">
                <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">Platform Capabilities</span>
                <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-[#0D1C15]">
                    Built for rigorous university coursework—not generic summaries.
                </h1>
                <p className="text-lg text-[#0D1C15]/75">
                    Every feature listed here is live and backed by real database persistence, strict Row-Level Security,
                    and transparent source citations.
                </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                {capabilities.map((cap) => {
                    const Icon = cap.icon;
                    return (
                        <article
                            key={cap.title}
                            className="bg-white rounded-2xl border border-[#0D1C15]/10 p-6 sm:p-7 space-y-4 shadow-sm hover:border-[#0D9467]/40 transition-colors"
                        >
                            <div className="w-11 h-11 rounded-xl bg-[#EDF2EC] text-[#0D9467] flex items-center justify-center">
                                <Icon className="w-5 h-5" aria-hidden="true" />
                            </div>
                            <h2 className="text-xl font-extrabold text-[#0D1C15]">{cap.title}</h2>
                            <p className="text-sm text-[#0D1C15]/75 leading-relaxed">{cap.desc}</p>
                            <div className="flex flex-wrap gap-2 pt-1">
                                {cap.tags.map((t) => (
                                    <span key={t} className="px-2.5 py-1 rounded-md bg-[#F7F5F0] text-[#0D1C15]/80 text-xs font-semibold">
                                        {t}
                                    </span>
                                ))}
                            </div>
                        </article>
                    );
                })}
            </div>

            <div className="bg-[#EDF2EC] rounded-2xl p-6 sm:p-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 border border-[#0D9467]/20">
                <div className="flex items-start gap-3">
                    <Lock className="w-5 h-5 text-[#0D9467] shrink-0 mt-1" aria-hidden="true" />
                    <div>
                        <h2 className="text-base font-extrabold text-[#0D1C15]">Privacy &amp; Institutional Governance Built-In</h2>
                        <p className="text-sm text-[#0D1C15]/75">
                            Role-based administration, content moderation queues, audit logs, GDPR data export, and instant account deletion.
                        </p>
                    </div>
                </div>
                <div className="flex gap-3 shrink-0">
                    <button type="button" onClick={() => onOpenAuth('signup')} className="px-5 py-2.5 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold">
                        Get Started Free
                    </button>
                    <button type="button" onClick={() => onNavigate('/pricing')} className="px-5 py-2.5 rounded-xl bg-white border border-[#0D1C15]/15 text-sm font-semibold">
                        Compare Plans
                    </button>
                </div>
            </div>
        </div>
    );
};

// =============================================================================
// 4. PRICING PAGE
// =============================================================================
export const PublicPricingPage: React.FC<PublicPageProps> = ({ onNavigate, onOpenAuth }) => {
    const [plans, setPlans] = useState<PlanQuotaConfig[]>(DEFAULT_PLANS);
    const [currency, setCurrency] = useState<'USD' | 'INR'>('USD');

    useEffect(() => {
        lectraApi.getBillingPlans()
            .then((res) => {
                if (res.plans?.length) setPlans(res.plans);
            })
            .catch(() => {});
    }, []);

    return (
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16 sm:py-20 space-y-12">
            <div className="max-w-3xl mx-auto text-center space-y-4">
                <span className="text-xs font-bold uppercase tracking-widest text-[#0D9467]">Transparent Academic Pricing</span>
                <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-[#0D1C15]">
                    Start free. Scale when exams ramp up.
                </h1>
                <p className="text-base sm:text-lg text-[#0D1C15]/75">
                    Every limit shown below is enforced server-side with real monthly usage tracking. Sandbox billing
                    supports Stripe (USD) and Razorpay (INR).
                </p>

                {/* Currency Switcher */}
                <div className="inline-flex items-center p-1 rounded-xl bg-white border border-[#0D1C15]/15 mt-2">
                    <button
                        type="button"
                        onClick={() => setCurrency('USD')}
                        className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-colors ${currency === 'USD' ? 'bg-[#0D1C15] text-white' : 'text-[#0D1C15]/70'}`}
                    >
                        USD ($ · Stripe)
                    </button>
                    <button
                        type="button"
                        onClick={() => setCurrency('INR')}
                        className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-colors ${currency === 'INR' ? 'bg-[#0D1C15] text-white' : 'text-[#0D1C15]/70'}`}
                    >
                        INR (₹ · Razorpay)
                    </button>
                </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-stretch">
                {plans.map((p) => {
                    const isFeatured = p.plan === 'student_plus';
                    const priceText =
                        p.plan === 'free'
                            ? currency === 'INR' ? '₹0' : '$0'
                            : currency === 'INR'
                                ? `₹${p.price_monthly_inr.toLocaleString('en-IN')}`
                                : `$${p.price_monthly_usd}`;
                    return (
                        <div
                            key={p.plan}
                            className={`rounded-2xl p-7 flex flex-col justify-between border ${
                                isFeatured
                                    ? 'bg-[#0D1C15] text-white border-[#0D1C15] shadow-xl'
                                    : 'bg-white text-[#0D1C15] border-[#0D1C15]/10 shadow-sm'
                            }`}
                        >
                            <div className="space-y-5">
                                <div className="flex items-center justify-between">
                                    <h2 className="text-xl font-extrabold">{p.display_name}</h2>
                                    {isFeatured && (
                                        <span className="px-2.5 py-0.5 rounded-full bg-[#00E599] text-[#0D1C15] text-[11px] font-bold">
                                            Most Popular
                                        </span>
                                    )}
                                </div>
                                <div className="flex items-baseline gap-1">
                                    <span className="text-4xl font-extrabold tracking-tight">{priceText}</span>
                                    <span className={`text-sm ${isFeatured ? 'text-white/70' : 'text-[#0D1C15]/60'}`}>/ month</span>
                                </div>
                                <p className={`text-sm ${isFeatured ? 'text-white/75' : 'text-[#0D1C15]/70'}`}>
                                    {p.plan === 'free' && 'Essential AI synthesis, OCR, basic study kits, and access to shared Section Vault notes.'}
                                    {p.plan === 'student_plus' && 'Higher AI quotas, 2 GB storage, full PDF/DOCX/Markdown exports, and advanced exam prep.'}
                                    {p.plan === 'institution' && 'University-wide RBAC administration, departments, faculty dashboards, moderation & analytics.'}
                                </p>
                                <ul className="space-y-2.5 text-sm pt-2">
                                    {[
                                        `${p.monthly_note_generations.toLocaleString()} monthly note generations`,
                                        `${p.monthly_uploads.toLocaleString()} monthly source uploads`,
                                        `${p.storage_limit_mb >= 1024 ? `${(p.storage_limit_mb / 1024).toFixed(0)} GB` : `${p.storage_limit_mb} MB`} encrypted storage`,
                                        `${p.monthly_study_kits.toLocaleString()} monthly study kits`,
                                        `Exports: ${p.export_formats.map((f) => f.toUpperCase()).join(', ')}`,
                                        'Nine-Section Vault & Cross-Section Comparison',
                                        ...(p.institution_admin ? ['Institutional Admin Portal, RBAC & Audit Logs'] : []),
                                    ].map((feat) => (
                                        <li key={feat} className="flex items-start gap-2.5">
                                            <Check className={`w-4 h-4 shrink-0 mt-0.5 ${isFeatured ? 'text-[#00E599]' : 'text-[#0D9467]'}`} aria-hidden="true" />
                                            <span>{feat}</span>
                                        </li>
                                    ))}
                                </ul>
                            </div>

                            <div className="pt-8">
                                {p.plan === 'institution' ? (
                                    <button
                                        type="button"
                                        onClick={() => onNavigate('/contact')}
                                        className="w-full py-3 rounded-xl bg-[#EDF2EC] hover:bg-[#0D9467] text-[#0D1C15] hover:text-white font-bold text-sm transition-colors"
                                    >
                                        Contact Institutional Sales
                                    </button>
                                ) : (
                                    <button
                                        type="button"
                                        onClick={() => onOpenAuth('signup')}
                                        className={`w-full py-3 rounded-xl font-bold text-sm transition-colors ${
                                            isFeatured
                                                ? 'bg-[#00E599] hover:bg-[#0D9467] text-[#0D1C15] hover:text-white'
                                                : 'bg-[#0D1C15] hover:bg-[#0D9467] text-white'
                                        }`}
                                    >
                                        {p.plan === 'free' ? 'Get Started Free' : 'Start Student Plus'}
                                    </button>
                                )}
                            </div>
                        </div>
                    );
                })}
            </div>

            <div className="rounded-2xl bg-white border border-[#0D1C15]/10 p-6 flex items-start gap-3 text-sm text-[#0D1C15]/75">
                <ShieldCheck className="w-5 h-5 text-[#0D9467] shrink-0 mt-0.5" aria-hidden="true" />
                <p>
                    <strong>Sandbox Billing Transparency:</strong> Paid upgrades currently run in sandbox test mode
                    (Stripe &amp; Razorpay adapters) until production merchant verification is enabled. LECTRA never
                    stores raw payment card numbers or CVVs.
                </p>
            </div>
        </div>
    );
};
