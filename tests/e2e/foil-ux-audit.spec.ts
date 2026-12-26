import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HYDRO = BASE + '/hydro.html';

const BENIGN = new RegExp([
  /favicon/i, /manifest/i, /ResizeObserver/i,
  /net::ERR/i, /ERR_BLOCKED/i,
  /loopback address space/i,
  /blocked by CORS policy/i,
  /Failed to load resource/i, /Failed to fetch/i,
  /WebGL/i,
].map((r) => r.source).join('|'));

test.use({ video: { mode: 'on', size: { width: 1280, height: 800 } } });

test.describe('CI computer-use UX audit', () => {
  test('guided hydrofoil deliverable, lab handoff, a11y and responsive layout', async ({ page }, testInfo) => {
    test.setTimeout(600_000);
    const dir = testInfo.outputPath('ux-audit');
    mkdirSync(dir, { recursive: true });
    const errors: string[] = [];
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    page.on('pageerror', (e) => errors.push('pageerror: ' + e.message));

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    const workbench = page.locator('.hydro-workbench');
    await expect(page.getByRole('heading', { name: /Cavitation-Safe Hydrofoil/i })).toBeVisible();
    await expect(workbench.getByRole('heading', { name: /Design study: e-Foil Cruiser/i })).toBeVisible();
    await expect(page.locator('header button').first()).toHaveText(/Checking local solver|Live solver|Backend|Static/i);
    await page.screenshot({ path: join(dir, '01-hydro-mission.png'), fullPage: false });

    const intentGuide = page.locator('.hydro-intent-guide');
    await expect(intentGuide.getByRole('heading', { name: /Intent guide: clarify before you compute/i })).toBeVisible();
    await intentGuide.getByRole('radio', { name: /^High-Speed Racing T-Foil/ }).check();
    await expect(workbench.getByRole('heading', { name: /Design study: High-Speed Racing T-Foil/i })).toBeVisible();
    await expect(intentGuide.locator('[role="status"]')).toContainText(/Highest screened cavitation-safe speed/i);
    await intentGuide.getByRole('radio', { name: /^Maximize cruise efficiency/ }).check();
    await expect(intentGuide.locator('[role="status"]')).toContainText(/Best non-cavitating L\/D/i);
    await intentGuide.getByRole('radio', { name: /^Produce a solver-ready 3D case/ }).check();
    await expect(intentGuide.locator('[role="status"]')).toContainText(/Live solve generates a parametric NACA 0012 case from these inputs/i);
    await intentGuide.getByRole('radio', { name: /^e-Foil Cruiser/ }).check();
    await expect(workbench.getByRole('heading', { name: /Design study: e-Foil Cruiser/i })).toBeVisible();
    await intentGuide.getByRole('radio', { name: /^Clear lift, drag and cavitation/ }).check();
    await intentGuide.getByRole('radio', { name: /^Screening report \+ envelope/ }).check();
    await expect(intentGuide.locator('[role="status"]')).toContainText(/Export the envelope CSV, HTML screening report and JSON manifest/i);
    await intentGuide.getByRole('button', { name: /Compute envelope/i }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '00-intent-guide.png'), fullPage: false });

    await workbench.getByRole('button', { name: 'Review geometry' }).click();
    await expect(workbench.getByText(/Verified 3D case/i).first()).toBeVisible();
    await page.screenshot({ path: join(dir, '02-geometry-delta.png'), fullPage: false });

    await workbench.getByRole('button', { name: 'Compute envelope' }).click();
    expect(await workbench.locator('tbody tr').count()).toBe(9);
    const csv = page.waitForEvent('download');
    await workbench.getByRole('button', { name: 'Export envelope CSV' }).click();
    const csvPath = await (await csv).path();
    expect(csvPath).toBeTruthy();
    expect(readFileSync(csvPath!, 'utf8').split('\n')[0]).toContain('speed_kt,aoa_deg');
    await page.screenshot({ path: join(dir, '03-operating-envelope.png'), fullPage: false });

    await workbench.getByRole('button', { name: 'Prepare solver & report' }).click();
    await expect(workbench.getByText(/Preflight to the live 3D solver/i)).toBeVisible();
    const report = page.waitForEvent('download');
    await workbench.getByRole('button', { name: 'Download report (HTML)' }).click();
    const reportText = readFileSync((await (await report).path())!, 'utf8');
    expect(reportText).toContain('Hydrofoil Screening Deliverable');
    expect(reportText).toContain('Assumptions ledger');
    expect(reportText).toContain('Deduced intent:');
    const manifest = page.waitForEvent('download');
    await workbench.getByRole('button', { name: 'Download manifest (JSON)' }).click();
    const manifestData = JSON.parse(readFileSync((await (await manifest).path())!, 'utf8'));
    expect(manifestData.notCodeCompliant).toBe(true);
    expect(manifestData.compatibility.depthModelled).toBe(false);
    expect(manifestData.intent.decisionLabel).toBe('Clear lift, drag and cavitation');
    expect(manifestData.intent.deliverableLabel).toBe('Screening report + envelope');
    await page.screenshot({ path: join(dir, '04-preflight-report.png'), fullPage: false });

    const gciPanel = workbench.locator('.hydro-gci-panel');
    await gciPanel.getByRole('button', { name: 'Run GCI (3 meshes)' }).click();
    await expect(gciPanel).toContainText(/GCI COMPLETE|GCI INCONCLUSIVE/i, { timeout: 20_000 });
    await expect(gciPanel).toContainText(/SYNTHETIC PREVIEW/i);
    expect(await gciPanel.locator('tbody tr').count()).toBe(3);
    await workbench.getByRole('button', { name: 'Run structured 2D GCI' }).click();
    await expect(gciPanel).toContainText(/synthetic preview of the structured 2D section GCI response shape/i, { timeout: 20_000 });
    await gciPanel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '07-gci-panel.png'), fullPage: false });

    await workbench.getByLabel('Trade-study candidate name').fill('Baseline e-foil');
    await workbench.getByRole('button', { name: 'Save design to trade study' }).click();
    await expect(workbench).toContainText(/1 candidate saved · GCI attached/i);
    await workbench.getByRole('button', { name: 'Geometry', exact: true }).click();
    await workbench.getByRole('spinbutton', { name: /Mean chord/ }).fill('0.16');
    await workbench.getByRole('button', { name: 'Solver & report' }).click();
    await workbench.getByLabel('Trade-study candidate name').fill('Larger chord');
    await workbench.getByRole('button', { name: 'Save design to trade study' }).click();
    await expect(workbench).toContainText(/2 candidates saved/i);

    const trade = page.locator('.hydro-trade-study');
    await expect(trade.getByRole('table', { name: 'Trade-study comparison table' })).toBeVisible();
    expect(await trade.locator('tbody tr').count()).toBe(2);
    await expect(trade).toContainText('Baseline e-foil');
    await expect(trade).toContainText('Larger chord');
    await expect(trade).toContainText('best');
    await expect(trade.getByRole('img', { name: 'Best L/D by candidate' })).toBeVisible();
    const comparisonCsv = page.waitForEvent('download');
    await trade.getByRole('button', { name: 'Export comparison CSV' }).click();
    const comparisonCsvText = readFileSync((await (await comparisonCsv).path())!, 'utf8');
    expect(comparisonCsvText).toContain('Baseline e-foil');
    expect(comparisonCsvText).toContain('Larger chord');
    const comparisonHtml = page.waitForEvent('download');
    await trade.getByRole('button', { name: 'Export comparison HTML' }).click();
    const comparisonHtmlText = readFileSync((await (await comparisonHtml).path())!, 'utf8');
    expect(comparisonHtmlText).toContain('Hydrofoil Trade Study Comparison');
    await trade.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '08-trade-study.png'), fullPage: false });

    const physicsPanel = page.locator('.hydro-physics-screens');
    await expect(physicsPanel.getByRole('heading', { name: 'Physics boundary screens' })).toBeVisible();
    await expect(physicsPanel).toContainText('Free surface & ventilation');
    await expect(physicsPanel).toContainText('Cavitation inception');
    await expect(physicsPanel).toContainText('Structural root bending (class screen)');
    await expect(physicsPanel).toContainText('Low-Re transition (AUV regime)');
    await expect(physicsPanel).toContainText('Unsteady motion (racing regime)');
    await physicsPanel.getByLabel('Physics outer material').selectOption('aluminium-6061');
    await physicsPanel.getByLabel('Spar cap thickness mm').fill('3');
    await expect(physicsPanel).toContainText(/exceeds the 276 MPa allowable/i);
    await physicsPanel.getByLabel('Physics outer material').selectOption('carbon-epoxy');
    await physicsPanel.getByLabel('Spar cap thickness mm').fill('4');
    await physicsPanel.getByLabel('Structural safety factor').fill('2');
    await expect(physicsPanel).toContainText(/is within 600 MPa \/ safety 2/i);
    const physicsJson = page.waitForEvent('download');
    await physicsPanel.getByRole('button', { name: 'Download physics screens JSON' }).click();
    const physicsDownload = await physicsJson;
    const physicsBody = JSON.parse(readFileSync((await physicsDownload.path())!, 'utf8'));
    expect(physicsBody.schemaVersion).toBe('foil-physics-screens/1');
    expect(physicsBody.structure.status).toBe('pass');
    expect(physicsBody.freeSurface.status).toBe('clear');
    await physicsPanel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '09-physics-screens.png'), fullPage: false });

    const hydroAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    expect(hydroAxe.violations.filter((v) => ['serious', 'critical'].includes(v.impact ?? ''))).toEqual([]);

    const labLink = workbench.getByRole('link', { name: /Open 3D Lab with study inputs/i });
    await labLink.scrollIntoViewIfNeeded();
    await labLink.click();
    await page.waitForURL(/index\.html/, { timeout: 20_000 });
    const banner = page.locator('.cfd-study-banner');
    await expect(banner).toBeVisible({ timeout: 30_000 });
    await expect(banner).toContainText('Study inputs received: e-Foil Cruiser');
    await page.locator('.cfd-study-report summary').click();
    await expect(page.getByRole('button', { name: 'Download report (HTML)' })).toBeVisible();
    await expect(page.locator('.cfd-study-intent')).toContainText('Deduced intent:');
    await page.screenshot({ path: join(dir, '05-lab-handoff.png'), fullPage: false });

    const labAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    expect(labAxe.violations.filter((v) => ['serious', 'critical'].includes(v.impact ?? ''))).toEqual([]);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(2);
    await page.locator('#nav-burger').click();
    await expect(page.locator('.app-sidebar')).toHaveClass(/open/);
    await page.screenshot({ path: join(dir, '06-phone-sidebar.png'), fullPage: false });
    await page.keyboard.press('Escape');
    await expect(page.locator('.app-sidebar')).not.toHaveClass(/open/);

    expect(errors.filter((e) => !BENIGN.test(e))).toEqual([]);
  });
});
