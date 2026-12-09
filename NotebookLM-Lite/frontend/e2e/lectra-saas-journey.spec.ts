import { test, expect } from '@playwright/test';

test.describe('LECTRA Public SaaS Website & Auth Entry E2E', () => {
    test('navigates public marketing site, pricing, contact, and opens signup modal', async ({ page }) => {
        await page.route('**/api/lectra/public/stats', async (route) => {
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                    universities_count: 3,
                    subjects_count: 6,
                    professors_count: 4,
                    shared_notes_count: 12,
                    sections_supported: 9,
                    plans: [],
                }),
            });
        });

        await page.route('**/api/lectra/billing/plans', async (route) => {
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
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
            });
        });

        await page.goto('/');
        await expect(
            page.getByRole('heading', {
                name: /Your Classroom Has Nine Sections\. Your Notes Should Have Them All\./i,
            })
        ).toBeVisible();

        // Navigate to How It Works
        await page.getByRole('button', { name: 'Explore How It Works' }).click();
        await expect(page.getByText(/Capture your professor’s whiteboard/i)).toBeVisible();

        // Navigate to Pricing & toggle INR
        await page.getByRole('navigation', { name: 'Primary' }).getByRole('button', { name: 'Pricing' }).click();
        await expect(page.getByText('$9')).toBeVisible();
        await page.getByRole('button', { name: /INR/i }).click();
        await expect(page.getByText('₹499')).toBeVisible();

        // Navigate to Privacy Policy
        await page.getByRole('contentinfo').getByRole('button', { name: 'Privacy Policy' }).click();
        await expect(page.getByRole('heading', { name: /Privacy Policy & Student Data Protection/i })).toBeVisible();

        // Open Get Started Free auth modal
        await page.getByRole('banner').getByRole('button', { name: /Get Started Free/i }).click();
        await expect(page.getByRole('dialog')).toBeVisible();
    });
});
