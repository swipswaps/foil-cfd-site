import { test, expect } from '@playwright/test';
import { existsSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HOME = BASE + '/';
const HYDRO = HOME + 'hydro.html';
const API = (process.env.FOIL_API || 'http://192.168.4.24:8002').replace(/\/$/, '');

const BENIGN = new RegExp([
  /favicon/i, /manifest/i, /ResizeObserver/i,
  /net::ERR/i, /ERR_BLOCKED/i,
  /loopback address space/i,
  /blocked by CORS policy/i,
  /WebGL/i,
].map(r => r.source).join('|'));

async function openLab(page) {
  if (!(await page.locator('#cfd').count())) {
    await page.getByRole('tab', { name: /3D Lab/i }).first().click();
  }
  await expect(page.locator('#cfd')).toBeVisible({ timeout: 15_000 });
}

async function openSidebar(page) {
  const burger = page.getByRole('button', { name: /open sidebar/i }).first();
  if (await burger.count()) await burger.click();
  await expect(page.locator('.app-sidebar').first()).toHaveClass(/open/, { timeout: 5_000 });
}

async function captureErrors(page) {
  const errs = [];
  page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  page.on('pageerror', e => errs.push('pageerror: ' + e.message));
  return errs;
}

test.describe('advanced: home + sidebar', () => {
  test('sidebar exposes device, NACA, STL and rotation controls', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    await openSidebar(page);
    await expect(page.getByRole('button', { name: 'Phone', exact: true })).toBeVisible();
    await expect(page.getByLabel('NACA 4-digit code')).toBeVisible();
    await expect(page.locator('input[type="file"]').first()).toHaveCount(1);
    const ranges = page.locator('.app-sidebar input[type="range"]');
    expect(await ranges.count()).toBeGreaterThanOrEqual(4);
  });

  test('NACA apply updates the scene status', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    await openSidebar(page);
    const input = page.getByLabel('NACA 4-digit code');
    await input.fill('2412');
    await page.locator('.upload-row').getByRole('button', { name: 'Apply' }).first().click();
    await expect(page.getByText('Showing: NACA 2412')).toBeVisible({ timeout: 10_000 });
  });

  test('STL upload loads a model', async ({ page }) => {
    const stl = '/tmp/foil-advanced-test.stl';
    writeFileSync(stl, [
      'solid test',
      '  facet normal 0 0 1',
      '    outer loop',
      '      vertex 0 0 0',
      '      vertex 1 0 0',
      '      vertex 0 1 0',
      '    endloop',
      '  endfacet',
      'endsolid test',
      '',
    ].join('\n'));
    await page.goto(HOME, { waitUntil: 'load' });
    await openSidebar(page);
    await page.locator('input[type="file"]').first().setInputFiles(stl);
    await expect(page.getByText(/Showing: foil-advanced-test\.stl/)).toBeVisible({ timeout: 15_000 });
  });

  test('CAD export check reports a watertight cube', async ({ page }) => {
    const stl = resolve('backend/fixtures/cube.stl');
    const errs = await captureErrors(page);
    await page.goto(HOME, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 15_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online; geometry check needs the local API');
    }
    await openSidebar(page);
    await page.locator('input[type="file"]').first().setInputFiles(stl);
    await expect(page.getByText(/Showing: cube\.stl/)).toBeVisible({ timeout: 15_000 });
    const status = page.locator('.geometry-status.ok').first();
    await expect(status).toContainText(/Watertight/i, { timeout: 15_000 });
    await expect(status).toContainText(/12 triangles/);
    expect(errs.filter(e => !BENIGN.test(e))).toEqual([]);
  });

  test('CFD Laboratory renders the Cp chart when backend is online', async ({ page }) => {
    const errs = await captureErrors(page);
    await page.goto(HOME, { waitUntil: 'load' });
    await page.waitForFunction(() => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText), null, { timeout: 15000 });
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online; chart is gated on backendOnline && datasetUrl');
    }
    await openLab(page);
    await page.locator('#cfd').scrollIntoViewIfNeeded();
    await expect(page.getByRole('heading', { name: /CFD Laboratory/i }).first()).toBeVisible({ timeout: 20_000 });
    const chart = page.locator('.cfd-chart svg').first();
    await expect(chart).toBeVisible({ timeout: 25_000 });
    await expect(page.locator('.cfd-chart').getByText('Upper').first()).toBeVisible();
    await expect(page.locator('.cfd-chart').getByText('Lower').first()).toBeVisible();
    expect(errs.filter(e => !BENIGN.test(e))).toEqual([]);
  });

  test('synthetic solve creates a job and keeps the lab rendered', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    await page.waitForFunction(() => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText), null, { timeout: 15000 });
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online');
    }
    await openLab(page);
    await openSidebar(page);
    const solve = page.getByRole('button', { name: /Run live solve|Preview field|Generate synthetic preview|Run simpleFoam/i }).first();
    await expect(solve).toBeVisible({ timeout: 10_000 });
    await solve.click();
    await expect(page.locator('.cfd-job-status')).toContainText(/completed|failed/i, { timeout: 45_000 });
    await expect(page.locator('.cfd-chart svg').first()).toBeVisible({ timeout: 20_000 });
  });
});

test.describe('advanced: hydro workbench', () => {
  test('presets update speed and depth readouts', async ({ page }) => {
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.getByRole('button', { name: /High-Speed Racing T-Foil \(38 kt\)/ }).click();
    await expect(page.getByText(/38\.0 kt/).first()).toBeVisible();
    await page.getByRole('button', { name: /Subsea AUV Hydroplane \(15 m depth\)/ }).click();
    await expect(page.getByText(/15\.00 m/).first()).toBeVisible();
  });

  test('cavitation banner and Cp chart render', async ({ page }) => {
    await page.goto(HYDRO, { waitUntil: 'load' });
    await expect(page.getByText(/CAVITATION-FREE ENVELOPE|CAVITATION INCEPTION DETECTED/).first()).toBeVisible();
    await expect(page.getByText('Leading Edge (x/c = 0)').first()).toBeVisible();
    await expect(page.locator('svg').first()).toBeVisible();
  });

  test('speed slider recalculates to max', async ({ page }) => {
    await page.goto(HYDRO, { waitUntil: 'load' });
    const slider = page.locator('input[type="range"]').first();
    await slider.evaluate((el) => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
      setter?.call(el, '48');
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await expect(page.getByText(/48\.0 kt/).first()).toBeVisible();
  });
});

test.describe('advanced: backend API', () => {
  test('default surface, solve, analysis and job surface', async ({ request }) => {
    const def = await request.get(`${API}/api/jobs/default/surface.vtp`, { failOnStatusCode: false });
    if (!def.ok()) test.skip(true, `backend not reachable at ${API}`);
    expect(def.status()).toBe(200);
    expect(await def.text()).toContain('VTKFile');

    const solve = await request.post(`${API}/api/solve`, { data: { case_id: 'naca0012' } });
    expect(solve.ok()).toBeTruthy();
    const { job_id } = await solve.json();
    expect(job_id).toBeTruthy();

    let status = '';
    for (let i = 0; i < 20; i++) {
      const r = await request.get(`${API}/api/jobs/${job_id}`);
      status = (await r.json()).status;
      if (status === 'completed' || status === 'failed') break;
      await new Promise(r => setTimeout(r, 500));
    }
    expect(status).toBe('completed');

    const analysis = await request.get(`${API}/api/jobs/${job_id}/analysis`);
    expect(analysis.status()).toBe(200);
    expect((await analysis.json()).n_points).toBeGreaterThan(0);

    const surface = await request.get(`${API}/api/jobs/${job_id}/surface.vtp`);
    expect(surface.status()).toBe(200);
    expect(await surface.text()).toContain('VTKFile');
  });

  test('geometry inspection returns a watertight manifest', async ({ request }) => {
    const health = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!health.ok()) test.skip(true, `backend not reachable at ${API}`);
    const body = readFileSync(resolve('backend/fixtures/cube.stl'));
    const res = await request.post(`${API}/api/geometry/inspect?filename=cube.stl&units=mm`, {
      data: body,
      headers: { 'Content-Type': 'application/octet-stream' },
    });
    expect(res.status()).toBe(200);
    const manifest = await res.json();
    expect(manifest.watertight).toBe(true);
    expect(manifest.triangles).toBe(12);
    expect(manifest.vertices).toBe(8);
    expect(manifest.volume_m3).toBeCloseTo(1e-9, 15);
  });

  test('rejects an unsafe case_id', async ({ request }) => {
    const health = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!health.ok()) test.skip(true, `backend not reachable at ${API}`);
    for (const case_id of ['../../etc', '/etc', 'naca0012/../..']) {
      const r = await request.post(`${API}/api/solve`, { data: { case_id }, failOnStatusCode: false });
      expect(r.status(), `case_id=${case_id}`).toBe(400);
    }
  });

  test('job retention keeps backend/jobs bounded', async ({ request }) => {
    const jobsDir = resolve('backend/jobs');
    if (!existsSync(jobsDir)) test.skip(true, 'backend/jobs not visible from the test runner');
    const count = () =>
      readdirSync(jobsDir, { withFileTypes: true }).filter((d) => d.isDirectory()).length;
    const max = Number(process.env.FOIL_MAX_JOBS || 32);

    for (let i = 0; i < max + 3; i++) {
      let r = await request.post(`${API}/api/solve`, {
        data: { case_id: 'naca0012' },
        failOnStatusCode: false,
      });
      for (let attempt = 0; attempt < 600 && r.status() === 429; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, 100));
        r = await request.post(`${API}/api/solve`, {
          data: { case_id: 'naca0012' },
          failOnStatusCode: false,
        });
      }
      expect(r.ok(), `solve ${i + 1} -> HTTP ${r.status()}`).toBeTruthy();
    }
    await new Promise((r) => setTimeout(r, 1500));

    expect(count()).toBeLessThanOrEqual(max + 2);
    const def = await request.get(`${API}/api/jobs/default/surface.vtp`);
    expect(def.status()).toBe(200);
    expect(await def.text()).toContain('VTKFile');
  });

  test('parametric hydrofoil solve and GCI preview', async ({ request }) => {
    const health = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!health.ok()) test.skip(true, `backend not reachable at ${API}`);
    const spec = {
      span_m: 0.92, chord_m: 0.14, aoa_deg: 4.5, speed_ms: 10.29,
      depth_m: 0.65, water_temp_c: 18, salinity_psu: 35, mesh_level: 2, iterations: 20,
    };
    const solve = await request.post(`${API}/api/solve`, { data: { case_id: 'hydrofoil', hydrofoil: spec } });
    expect(solve.ok()).toBeTruthy();
    const { job_id } = await solve.json();
    expect(job_id).toBeTruthy();
    let status = '';
    let jobBody: Record<string, any> = {};
    for (let i = 0; i < 40; i++) {
      const r = await request.get(`${API}/api/jobs/${job_id}`);
      jobBody = await r.json();
      status = jobBody.status;
      if (status === 'completed' || status === 'failed') break;
      await new Promise((r) => setTimeout(r, 250));
    }
    expect(status).toBe('completed');
    expect(jobBody.study?.spec?.span_m).toBeCloseTo(0.92, 3);
    expect(jobBody.study?.area_m2).toBeCloseTo(0.1288, 4);
    const analysis = await request.get(`${API}/api/jobs/${job_id}/analysis`);
    expect(analysis.status()).toBe(200);
    const gci = await request.post(`${API}/api/hydrofoil/gci`, { data: { ...spec, iterations: 30 } });
    expect(gci.ok()).toBeTruthy();
    const gciBody = await gci.json();
    expect(gciBody.synthetic).toBe(true);
    expect(gciBody.levels).toHaveLength(3);
    expect(gciBody.gci.cd.status).toMatch(/ok|inconclusive/);
    const structured = await request.post(`${API}/api/hydrofoil/gci`, { data: { ...spec, mode: 'structured2d', iterations: 120 } });
    expect(structured.ok()).toBeTruthy();
    const structuredBody = await structured.json();
    expect(structuredBody.mesh_mode).toBe('structured2d');
    expect(structuredBody.synthetic).toBe(true);
    expect(structuredBody.levels).toHaveLength(3);
  });
});

test.describe('advanced: rendering', () => {
  test('hero canvas present or explicit WebGL fallback', async ({ page }) => {
    await page.goto(HOME, { waitUntil: 'load' });
    const canvas = page.locator('canvas').first();
    if (await canvas.count()) {
      await expect(canvas).toBeVisible({ timeout: 15_000 });
      const box = await canvas.boundingBox();
      expect(box?.width || 0).toBeGreaterThan(50);
      expect(box?.height || 0).toBeGreaterThan(50);
    } else {
      await expect(page.getByText(/WebGL|3D scene unavailable|not supported/i).first()).toBeVisible({ timeout: 15_000 });
    }
  });
});
