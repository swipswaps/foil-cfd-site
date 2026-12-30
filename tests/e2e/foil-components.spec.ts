import { test, expect } from '@playwright/test';
import { resolve } from 'node:path';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HOME = BASE + '/';
const HYDRO = HOME + 'hydro.html';

const BENIGN = new RegExp([
  /favicon/i, /manifest/i, /ResizeObserver/i,
  /net::ERR/i, /ERR_BLOCKED/i,
  /loopback address space/i, /blocked by CORS policy/i,
  /Failed to load resource/i, /Failed to fetch/i, /WebGL/i,
].map(r => r.source).join('|'));

function collect(page: import('@playwright/test').Page) {
  const e: string[] = [];
  page.on('console', m => { if (m.type() === 'error') e.push(m.text()); });
  page.on('pageerror', x => e.push('pageerror: ' + x.message));
  return e;
}

async function openLab(page: import('@playwright/test').Page) {
  if (!(await page.locator('#cfd').count())) {
    const tab = page.getByRole('tab', { name: /3D Lab/i }).first();
    if (await tab.count()) await tab.click();
    else await page.getByRole('link', { name: /Open 3D CFD Lab/i }).first().click();
  }
  await expect(page.locator('#cfd')).toBeVisible({ timeout: 15_000 });
}

test.describe('shell components', () => {
  test('navbar: brand, links, burger toggles the sidebar', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(HOME, { waitUntil: 'load' });
    await expect(page.locator('.nav-bar')).toBeVisible();
    await expect(page.locator('.nav-brand')).toContainText(/FOIL/i);
    expect(await page.locator('.nav-links a').count()).toBeGreaterThanOrEqual(3);
    await expect(page.getByRole('link', { name: 'Guide', exact: true }).first()).toBeVisible();
    await expect(page.getByRole('link', { name: /GitHub/i }).first()).toBeVisible();

    const burger = page.locator('.nav-burger').first();
    await expect(burger).toBeVisible();
    await burger.click();
    const sidebar = page.locator('.app-sidebar').first();
    await expect(sidebar).toHaveClass(/open/, { timeout: 5_000 });
    await expect(burger).toHaveAttribute('aria-label', /close sidebar/i);
  });

  test('guide explains every tool and filters', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    await expect(page.getByRole('heading', { name: /How to use every tool/i }).first()).toBeVisible({ timeout: 15_000 });
    const guide = page.locator('#guide');
    expect(await guide.locator('.guide-item').count()).toBeGreaterThan(30);
    for (const area of [
      /Run it locally/i, /Sidebar tools/i, /3D Lab tools/i, /Analysis cards/i,
      /Concepts and units/i, /Hydro page/i, /Troubleshooting/i,
    ]) {
      await expect(guide.getByRole('heading', { name: area }).first()).toBeVisible();
    }
    for (const entry of [
      /Start the local stack/i, /3D viewer camera/i, /Screening forces/i,
      /Cavitation envelope/i, /Keyboard shortcuts/i, /Reynolds number/i,
    ]) {
      await expect(guide.getByRole('heading', { name: entry }).first()).toBeVisible();
    }
    const filter = guide.getByLabel('Filter the guide');
    await filter.fill('probe');
    expect(await guide.locator('.guide-item').count()).toBeGreaterThan(0);
    await expect(guide.getByRole('heading', { name: /Probe the surface/i }).first()).toBeVisible();
    await filter.fill('zzzz-not-a-tool');
    await expect(guide.locator('.guide-empty')).toBeVisible();
  });

  test('BackendBadge is a live, non-empty status', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    const badge = page.locator('.backend-badge').first();
    await expect(badge).toBeVisible({ timeout: 20_000 });
    await expect(badge).toHaveAttribute('role', 'status');
    await expect(badge).toContainText(/online|offline|static|unavail|connect|live|ready/i, { timeout: 20_000 });
  });

  test('footer offers the donation links', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    const footer = page.locator('.footer').first();
    await expect(footer).toContainText(/airjos@yahoo\.com/);
    await expect(footer.getByRole('link', { name: /Cash App/i })).toHaveAttribute(
      'href',
      'https://cash.app/$swipswaps',
    );
  });

  test('sidebar: STL validation shows a watertight manifest', async ({ page }) => {
    await page.route('**/api/health', r => r.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'online', backend: 'test', solver_available: false }),
    }));
    await page.route('**/api/geometry/inspect*', r => r.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        format: 'stl', units: 'unknown', scale_to_m: null, vertices: 8, triangles: 12,
        dimensions: [1, 1, 1], dimensions_m: null, volume: 1, volume_m3: null,
        watertight: true, boundary_edges: 0, nonmanifold_edges: 0,
        inconsistent_edges: 0, degenerate_triangles: 0, warnings: [],
        source: { filename: 'cube.stl', bytes: 1249, sha256: 'test' },
      }),
    }));
    await page.goto(HOME, { waitUntil: 'load' });
    const burger = page.locator('.nav-burger').first();
    if (await burger.count()) await burger.click();
    await expect(page.locator('.app-sidebar').first()).toHaveClass(/open/, { timeout: 5_000 });
    await page.locator('input[type="file"]').first().setInputFiles(resolve('backend/fixtures/cube.stl'));
    await expect(page.getByText(/Showing: cube\.stl/)).toBeVisible({ timeout: 15_000 });
    const status = page.locator('.geometry-status.ok').first();
    await expect(status).toContainText(/Watertight/i, { timeout: 15_000 });
    await expect(status).toContainText(/12 triangles/);
  });

  test('hero, projects showcase and README section render', async ({ page }) => {
    const errs = collect(page);
    await page.goto(HOME, { waitUntil: 'load' });
    await expect(page.getByRole('link', { name: /Open 3D CFD Lab/i }).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole('heading', { name: /CFD & 3D Projects/i }).first()).toBeVisible();
    expect(await page.locator('.project-card').count()).toBeGreaterThanOrEqual(2);
    await expect(page.locator('.project-name').first()).toBeVisible();
    await expect(page.getByRole('heading', { name: /README/i }).first()).toBeVisible();
    expect(errs.filter(e => !BENIGN.test(e))).toEqual([]);
  });

  test('sidebar: device, NACA, upload and rotation controls', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    const burger = page.locator('.nav-burger').first();
    if (await burger.count()) await burger.click();
    await expect(page.locator('.app-sidebar').first()).toHaveClass(/open/, { timeout: 5_000 });
    await expect(page.getByRole('button', { name: 'Phone', exact: true })).toBeVisible();
    await expect(page.getByLabel('NACA 4-digit code')).toBeVisible();
    expect(await page.locator('.app-sidebar input[type="file"]').count()).toBeGreaterThanOrEqual(1);
    expect(await page.locator('.app-sidebar input[type="range"]').count()).toBeGreaterThanOrEqual(4);
  });
});

test.describe('CFD lab components', () => {
  test('lab chrome: heading, field, freestream, actions, chart, viewer', async ({ page }) => {
    test.setTimeout(120_000);
    const errs = collect(page);
    await page.goto(HOME, { waitUntil: 'load' });
    await openLab(page);
    await page.locator('#cfd').scrollIntoViewIfNeeded();
    await expect(page.getByRole('heading', { name: /CFD Laboratory/i }).first()).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('.cfd-lab-field').first()).toBeVisible();
    await expect(page.locator('[aria-label="Free-stream conditions"]')).toBeVisible();
    for (const name of [/Reset/i, /Top/i, /Side/i]) {
      const b = page.getByRole('button', { name }).first();
      if (await b.count()) await expect(b).toBeVisible();
    }
    await expect(page.locator('.cfd-chart svg').first()).toBeVisible({ timeout: 25_000 });
    const head = page.locator('.cfd-vtk-head');
    const fallback = page.getByText(/3D scene unavailable|WebGL/i).first();
    await expect(head.or(fallback).first()).toBeVisible({ timeout: 30_000 });
    if (await head.count()) await expect(head).toContainText(/VTK|pts|cells|init|unavailable|WebGL/i, { timeout: 20_000 });
    expect(errs.filter(e => !BENIGN.test(e))).toEqual([]);
  });

  test('online: synthetic solve yields a terminal job and keeps the lab', async ({ page }) => {
    test.setTimeout(150_000);
    await page.goto(HOME, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Static mode|Backend offline|Backend unavail/i.test(document.body.innerText),
      null, { timeout: 20_000 },
    );
    const online = (await page.locator('.backend-badge').getByText(/Live solver|Backend online/i).count()) > 0;
    if (!online) test.skip(true, 'backend offline: online solve needs a build with VITE_BACKEND_URL + a running backend');
    await openLab(page);
    // the solve control lives in the sidebar (onCfdSolve), so open it first
    const burger = page.locator('.nav-burger').first();
    if (await burger.count()) await burger.click();
    await expect(page.locator('.app-sidebar').first()).toHaveClass(/open/, { timeout: 5_000 });
    const solve = page.getByRole('button', { name: /Run live solve|Preview field|Generate synthetic preview|Run simpleFoam/i }).first();
    await expect(solve).toBeVisible({ timeout: 15_000 });
    // The full backend now defaults to the verified 3D hydrofoil case.
    // This test is the fast channel/synthetic path, so select naca0012.
    const caseSelect = page.locator('.cfd-case-picker select');
    if (await caseSelect.count()) await caseSelect.selectOption('naca0012');
    await solve.click();
    await expect(page.locator('.cfd-job-status')).toContainText(/completed|failed/i, { timeout: 90_000 });
    await expect(page.locator('.cfd-chart svg').first()).toBeVisible({ timeout: 25_000 });
  });
});

test.describe('hydro workbench components', () => {
  test('presets update readouts, cavitation + Cp chart render', async ({ page }) => {
    test.setTimeout(120_000);
    const errs = collect(page);
    await page.goto(HYDRO, { waitUntil: 'load' });
    const preset = page.getByRole('button', { name: /High-Speed Racing T-Foil \(38 kt\)/ }).first();
    await expect(preset).toBeVisible({ timeout: 15_000 });
    await preset.click();
    await expect(page.getByText(/38\.0 kt/).first()).toBeVisible();
    await expect(page.locator('svg').first()).toBeVisible({ timeout: 20_000 });
    expect(errs.filter(e => !BENIGN.test(e))).toEqual([]);
  });
});

test.describe('layout + retry regressions', () => {
  const BE = /\/\/(?:127\.0\.0\.1|localhost):(?:8000|8002)\//;

  test('backend badge never overlaps the hero tabs or the lab header', async ({ page }) => {
    await page.route(BE, r => r.abort('failed'));
    await page.goto(HOME + '#cfd', { waitUntil: 'load' });
    await expect(page.locator('.cfd-lab-head').first()).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(300);
    const box = (sel: string) => page.locator(sel).first().evaluate(el => {
      const r = el.getBoundingClientRect();
      return { l: r.left, t: r.top, r: r.right, b: r.bottom };
    });
    const badge = await box('.backend-badge');
    for (const sel of ['[role="tablist"]', '.cfd-lab-head', '[aria-label="Free-stream conditions"]']) {
      const o = await box(sel).catch(() => null);
      if (!o) continue;
      const area = Math.max(0, Math.min(badge.r, o.r) - Math.max(badge.l, o.l)) *
                   Math.max(0, Math.min(badge.b, o.b) - Math.max(badge.t, o.t));
      expect(area, sel + ' overlaps the backend badge').toBe(0);
    }
  });

  test('lab sections do not overlap following media and wind field stays bounded', async ({ page }) => {
    await page.route(BE, r => r.abort('failed'));
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(HOME + '#cfd', { waitUntil: 'load' });
    await expect(page.locator('.cfd-wind-field')).toBeVisible({ timeout: 30_000 });
    const metrics = await page.evaluate(() => {
      const box = (sel: string) => {
        const el = document.querySelector(sel);
        if (!el) return null;
        const r = el.getBoundingClientRect();
        return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width };
      };
      return {
        hero: box('.hero-section'),
        surface: box('.cfd-surface-pressure'),
        panel: box('.cfd-panel-flow'),
        wind: box('.cfd-wind-field'),
        windSvg: box('.cfd-wind-field-svg'),
        media: box('#media'),
        overflow: document.documentElement.scrollWidth - window.innerWidth,
      };
    });
    expect(metrics.hero && metrics.media && metrics.media.top).toBeGreaterThanOrEqual((metrics.hero?.bottom ?? 0) - 1);
    expect(metrics.surface && metrics.panel && metrics.panel.top).toBeGreaterThanOrEqual((metrics.surface?.bottom ?? 0) - 1);
    expect(metrics.panel && metrics.wind && metrics.wind.top).toBeGreaterThanOrEqual((metrics.panel?.bottom ?? 0) - 1);
    expect(metrics.windSvg?.width ?? 9999).toBeLessThanOrEqual(660);
    expect(metrics.windSvg?.left ?? 0).toBeGreaterThanOrEqual(0);
    expect(metrics.windSvg?.right ?? 9999).toBeLessThanOrEqual(1280);
    expect(metrics.overflow).toBeLessThanOrEqual(2);
  });

  test('Retry flips offline -> online when a loopback backend answers', async ({ page }) => {
    await page.route(BE, r => r.abort('failed'));
    await page.goto(HOME, { waitUntil: 'load' });
    await expect(page.locator('.backend-badge')).toContainText(/Static demo|Static mode|offline|unavail/i, { timeout: 20_000 });
    await openLab(page);
    await page.unroute(BE);
    await page.route('**/api/health', r => r.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'online', backend: 'test', solver_available: true, blockMesh_available: true, vtk_data_available: true }),
    }));
    await page.locator('.backend-retry').first().click();
    await expect(page.locator('.backend-badge')).toContainText(/Live solver|Backend online/i, { timeout: 20_000 });
    await expect(page.locator('.cfd-lab-status')).toContainText(/Solver ready|OpenFOAM ready/i, { timeout: 20_000 });
  });
});
