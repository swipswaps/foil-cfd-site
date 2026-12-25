import { test, expect } from '@playwright/test';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HYDRO = BASE + '/hydro.html';

const BENIGN = new RegExp([
  /favicon/i, /manifest/i, /ResizeObserver/i,
  /net::ERR/i, /ERR_BLOCKED/i,
  /loopback address space/i,
  /blocked by CORS policy/i,
  /WebGL/i,
].map((r) => r.source).join('|'));

test.describe('hydrofoil design study deliverable', () => {
  test('four-step study exports envelope, report, manifest and hands off to the lab', async ({ page }) => {
    test.setTimeout(120_000);
    const errs: string[] = [];
    page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
    page.on('pageerror', (e) => errs.push('pageerror: ' + e.message));
    await page.goto(HYDRO, { waitUntil: 'load' });
    const workbench = page.locator('.hydro-workbench');
    await expect(workbench).toBeVisible();
    await expect(workbench.getByRole('heading', { name: /Design study: e-Foil Cruiser/i })).toBeVisible();
    const intentGuide = page.locator('.hydro-intent-guide');
    await expect(intentGuide).toBeVisible();
    await expect(intentGuide.locator('[role="status"]')).toContainText(/9\/9 envelope points clear cavitation/i);
    await intentGuide.getByRole('radio', { name: /^Screening report \+ envelope/ }).check();
    await expect(intentGuide.locator('[role="status"]')).toContainText(/Export the envelope CSV, HTML screening report and JSON manifest/i);

    await workbench.getByRole('button', { name: 'Review geometry' }).click();
    await expect(workbench.getByText(/Verified 3D case/i).first()).toBeVisible();
    await workbench.getByRole('button', { name: 'Compute envelope' }).click();
    const rows = workbench.locator('tbody tr');
    expect(await rows.count()).toBe(9);
    const csv = page.waitForEvent('download');
    await workbench.getByRole('button', { name: 'Export envelope CSV' }).click();
    expect((await csv).suggestedFilename()).toMatch(/envelope\.csv$/);

    await workbench.getByRole('button', { name: 'Prepare solver & report' }).click();
    await expect(workbench.getByText(/Preflight to the live 3D solver/i)).toBeVisible();
    const report = page.waitForEvent('download');
    await workbench.getByRole('button', { name: 'Download report (HTML)' }).click();
    expect((await report).suggestedFilename()).toMatch(/screening-report\.html$/);
    const manifest = page.waitForEvent('download');
    await workbench.getByRole('button', { name: 'Download manifest (JSON)' }).click();
    expect((await manifest).suggestedFilename()).toMatch(/manifest\.json$/);

    const link = await workbench.getByRole('link', { name: /Open 3D Lab with study inputs/i }).getAttribute('href');
    expect(link).toContain('useCase=e-foil');
    expect(link).toContain('span=0.92');
    expect(link).toContain('chord=0.14');
    expect(link).toContain('decision=balanced');
    expect(link).toContain('deliverable=report');
    expect(errs.filter((e) => !BENIGN.test(e))).toEqual([]);
  });

  test('lab shows the study handoff banner and deliverable exports', async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto(`${BASE}/?useCase=e-foil&span=0.92&chord=0.14&aoa=4.5&depth=0.65&decision=efficiency&deliverable=solver#cfd`, { waitUntil: 'load' });
    const banner = page.locator('.cfd-study-banner');
    await expect(banner).toBeVisible({ timeout: 20_000 });
    await expect(banner).toContainText('Study inputs received: e-Foil Cruiser');
    await expect(banner).toContainText('0.92 m span');
    await expect(banner).toContainText('Live solve generates a parametric NACA 0012 case');
    const report = page.locator('.cfd-study-report');
    await expect(report).toBeVisible();
    await report.locator('summary').click();
    await expect(report.getByRole('button', { name: 'Download report (HTML)' })).toBeVisible();
    await expect(report.getByRole('button', { name: 'Download manifest (JSON)' })).toBeVisible();
    await expect(report.locator('.cfd-study-intent')).toContainText(/Best non-cavitating L\/D/i);
    await banner.getByRole('button', { name: 'Dismiss study banner' }).click();
    await expect(banner).toHaveCount(0);
  });
});
