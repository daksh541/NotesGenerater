import React, { useState } from 'react';
import { BookOpen, Menu, X, ArrowRight, ShieldCheck, Layers } from 'lucide-react';

export type PublicRoutePath =
    | '/'
    | '/how-it-works'
    | '/features'
    | '/pricing'
    | '/about'
    | '/contact'
    | '/faq'
    | '/help'
    | '/privacy'
    | '/terms'
    | '/cookies'
    | '/copyright'
    | '/account-deletion';

interface PublicLayoutProps {
    currentPath: PublicRoutePath;
    isAuthenticated: boolean;
    onNavigate: (path: string) => void;
    onOpenAuth: (mode: 'login' | 'signup') => void;
    children: React.ReactNode;
}

const NAV_LINKS: Array<{ label: string; path: PublicRoutePath }> = [
    { label: 'How It Works', path: '/how-it-works' },
    { label: 'Features', path: '/features' },
    { label: 'Pricing', path: '/pricing' },
    { label: 'About', path: '/about' },
    { label: 'Help Center', path: '/help' },
    { label: 'Contact', path: '/contact' },
];

export const PublicLayout: React.FC<PublicLayoutProps> = ({
    currentPath,
    isAuthenticated,
    onNavigate,
    onOpenAuth,
    children,
}) => {
    const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

    const handleNav = (path: string) => {
        setMobileMenuOpen(false);
        onNavigate(path);
        window.scrollTo({ top: 0, behavior: 'smooth' });
    };

    return (
        <div className="min-h-screen flex flex-col bg-[#F7F5F0] text-[#0D1C15] selection:bg-[#00E599]/30 selection:text-[#0D1C15]">
            <a
                href="#public-main-content"
                className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:px-4 focus:py-2 focus:rounded-lg focus:bg-[#0D1C15] focus:text-white focus:font-semibold"
            >
                Skip to main content
            </a>

            {/* Sticky Top Navbar */}
            <header className="sticky top-0 z-40 bg-[#F7F5F0]/90 backdrop-blur-md border-b border-[#0D1C15]/10">
                <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
                    {/* Brand */}
                    <button
                        type="button"
                        onClick={() => handleNav('/')}
                        className="flex items-center gap-2.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0D9467] rounded-lg px-1 py-1"
                    >
                        <div className="w-9 h-9 rounded-xl bg-[#0D1C15] text-[#00E599] flex items-center justify-center shadow-sm">
                            <BookOpen className="w-5 h-5" aria-hidden="true" />
                        </div>
                        <div>
                            <span className="text-lg font-extrabold tracking-tight text-[#0D1C15] block leading-none">
                                LECTRA
                            </span>
                            <span className="text-[10px] font-semibold uppercase tracking-widest text-[#0D9467] block mt-0.5">
                                Academic SaaS
                            </span>
                        </div>
                    </button>

                    {/* Desktop Primary Nav */}
                    <nav aria-label="Primary" className="hidden lg:flex items-center gap-1">
                        {NAV_LINKS.map((item) => {
                            const active = currentPath === item.path;
                            return (
                                <button
                                    key={item.path}
                                    type="button"
                                    onClick={() => handleNav(item.path)}
                                    aria-current={active ? 'page' : undefined}
                                    className={`px-3.5 py-2 rounded-lg text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0D9467] ${
                                        active
                                            ? 'bg-[#EDF2EC] text-[#0D1C15]'
                                            : 'text-[#0D1C15]/75 hover:text-[#0D1C15] hover:bg-[#0D1C15]/5'
                                    }`}
                                >
                                    {item.label}
                                </button>
                            );
                        })}
                    </nav>

                    {/* Actions */}
                    <div className="hidden md:flex items-center gap-2.5">
                        {isAuthenticated ? (
                            <button
                                type="button"
                                onClick={() => handleNav('/app/dashboard')}
                                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white text-sm font-semibold transition-colors shadow-sm"
                            >
                                Open Workspace
                                <ArrowRight className="w-4 h-4" aria-hidden="true" />
                            </button>
                        ) : (
                            <>
                                <button
                                    type="button"
                                    onClick={() => onOpenAuth('login')}
                                    className="px-4 py-2 rounded-xl text-sm font-semibold text-[#0D1C15] hover:bg-[#0D1C15]/5 transition-colors"
                                >
                                    Sign In
                                </button>
                                <button
                                    type="button"
                                    onClick={() => onOpenAuth('signup')}
                                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0D1C15] hover:bg-[#0D9467] text-white text-sm font-semibold transition-colors shadow-sm"
                                >
                                    Get Started Free
                                    <ArrowRight className="w-4 h-4 text-[#00E599]" aria-hidden="true" />
                                </button>
                            </>
                        )}
                    </div>

                    {/* Mobile Hamburger */}
                    <button
                        type="button"
                        aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
                        aria-expanded={mobileMenuOpen}
                        onClick={() => setMobileMenuOpen((v) => !v)}
                        className="lg:hidden p-2 rounded-lg text-[#0D1C15] hover:bg-[#0D1C15]/5 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0D9467]"
                    >
                        {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
                    </button>
                </div>

                {/* Mobile Drawer */}
                {mobileMenuOpen && (
                    <div className="lg:hidden border-t border-[#0D1C15]/10 bg-white px-4 py-4 space-y-2 shadow-lg">
                        <nav aria-label="Mobile Primary" className="flex flex-col space-y-1">
                            {NAV_LINKS.map((item) => (
                                <button
                                    key={item.path}
                                    type="button"
                                    onClick={() => handleNav(item.path)}
                                    aria-current={currentPath === item.path ? 'page' : undefined}
                                    className={`text-left px-3 py-2.5 rounded-lg text-sm font-semibold ${
                                        currentPath === item.path
                                            ? 'bg-[#EDF2EC] text-[#0D1C15]'
                                            : 'text-[#0D1C15]/80 hover:bg-[#F7F5F0]'
                                    }`}
                                >
                                    {item.label}
                                </button>
                            ))}
                        </nav>
                        <div className="pt-3 border-t border-[#0D1C15]/10 flex flex-col gap-2">
                            {isAuthenticated ? (
                                <button
                                    type="button"
                                    onClick={() => handleNav('/app/dashboard')}
                                    className="w-full py-2.5 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold"
                                >
                                    Open Workspace
                                </button>
                            ) : (
                                <>
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setMobileMenuOpen(false);
                                            onOpenAuth('login');
                                        }}
                                        className="w-full py-2.5 rounded-xl border border-[#0D1C15]/20 text-sm font-semibold text-[#0D1C15]"
                                    >
                                        Sign In
                                    </button>
                                    <button
                                        type="button"
                                        onClick={() => {
                                            setMobileMenuOpen(false);
                                            onOpenAuth('signup');
                                        }}
                                        className="w-full py-2.5 rounded-xl bg-[#0D1C15] text-white text-sm font-semibold"
                                    >
                                        Get Started Free
                                    </button>
                                </>
                            )}
                        </div>
                    </div>
                )}
            </header>

            {/* Main Content */}
            <main id="public-main-content" className="flex-1">
                {children}
            </main>

            {/* Footer */}
            <footer className="bg-[#0D1C15] text-[#F7F5F0] border-t border-white/10">
                <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14">
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-10 pb-10 border-b border-white/10">
                        <div className="lg:col-span-2 space-y-4">
                            <div className="flex items-center gap-2.5">
                                <div className="w-9 h-9 rounded-xl bg-[#00E599] text-[#0D1C15] flex items-center justify-center">
                                    <Layers className="w-5 h-5" aria-hidden="true" />
                                </div>
                                <span className="text-xl font-extrabold tracking-tight">LECTRA</span>
                            </div>
                            <p className="text-sm text-[#F7F5F0]/75 max-w-sm leading-relaxed">
                                One Classroom. Nine Sections. One Master Notebook. Turning university lectures,
                                whiteboards, and official textbooks into verifiable academic knowledge.
                            </p>
                            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/5 border border-white/10 text-xs text-[#00E599] font-medium">
                                <ShieldCheck className="w-4 h-4" aria-hidden="true" />
                                Consent-first sharing &amp; Row-Level Security
                            </div>
                        </div>

                        <div>
                            <h2 className="text-xs font-bold uppercase tracking-wider text-[#00E599] mb-4">Product</h2>
                            <ul className="space-y-2.5 text-sm text-[#F7F5F0]/75">
                                <li><button type="button" onClick={() => handleNav('/how-it-works')} className="hover:text-white">How It Works</button></li>
                                <li><button type="button" onClick={() => handleNav('/features')} className="hover:text-white">Features</button></li>
                                <li><button type="button" onClick={() => handleNav('/pricing')} className="hover:text-white">Pricing</button></li>
                                <li><button type="button" onClick={() => handleNav('/faq')} className="hover:text-white">FAQ</button></li>
                            </ul>
                        </div>

                        <div>
                            <h2 className="text-xs font-bold uppercase tracking-wider text-[#00E599] mb-4">Company &amp; Support</h2>
                            <ul className="space-y-2.5 text-sm text-[#F7F5F0]/75">
                                <li><button type="button" onClick={() => handleNav('/about')} className="hover:text-white">About LECTRA</button></li>
                                <li><button type="button" onClick={() => handleNav('/help')} className="hover:text-white">Help Center</button></li>
                                <li><button type="button" onClick={() => handleNav('/contact')} className="hover:text-white">Contact &amp; Institutions</button></li>
                                <li><button type="button" onClick={() => handleNav('/account-deletion')} className="hover:text-white">Account Deletion</button></li>
                            </ul>
                        </div>

                        <div>
                            <h2 className="text-xs font-bold uppercase tracking-wider text-[#00E599] mb-4">Legal &amp; Trust</h2>
                            <ul className="space-y-2.5 text-sm text-[#F7F5F0]/75">
                                <li><button type="button" onClick={() => handleNav('/privacy')} className="hover:text-white">Privacy Policy</button></li>
                                <li><button type="button" onClick={() => handleNav('/terms')} className="hover:text-white">Terms of Service</button></li>
                                <li><button type="button" onClick={() => handleNav('/cookies')} className="hover:text-white">Cookie Policy</button></li>
                                <li><button type="button" onClick={() => handleNav('/copyright')} className="hover:text-white">Academic Content &amp; Copyright</button></li>
                            </ul>
                        </div>
                    </div>

                    <div className="pt-8 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-[#F7F5F0]/60">
                        <p>© {new Date().getFullYear()} LECTRA Academic Technologies. Built for university students and faculty.</p>
                        <p>Private uploads stay private unless explicitly shared by the author.</p>
                    </div>
                </div>
            </footer>
        </div>
    );
};
