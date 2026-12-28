import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HYDRO = BASE + '/hydro.html';
const API = (process.env.FOIL_API || 'http://192.168.4.24:8002').replace(/\/$/, '');

const BENIGN = new RegExp([
  /favicon/i, /manifest/i, /ResizeObserver/i,
  /net::ERR/i, /ERR_BLOCKED/i,
  /loopback address space/i,
  /blocked by CORS policy/i,
  /Failed to load resource/i, /Failed to fetch/i,
  /WebGL/i,
].map((r) => r.source).join('|'));

interface ViolationLike {
  id: string;
  impact?: string | null;
  nodes: unknown[];
}

function seriousOrCritical(violations: ViolationLike[], url: string): string[] {
  return violations
    .filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    .map((violation) => `${violation.id}(${violation.nodes.length}) on ${url}`);
}

test.use({ video: { mode: 'on', size: { width: 1280, height: 800 } } });

test.describe('arbitrary STL/OBJ GCI', () => {
  test('geometry GCI API validates uploads and polls an async job', async ({ request }) => {
    test.setTimeout(240_000);
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const health = await healthRes.json();
    const fixturePath = resolve('backend/fixtures/gci-bluff-box.stl');
    const fixture = readFileSync(fixturePath);
    const sha = createHash('sha256').update(fixture).digest('hex');

    const badMesh = await request.post(`${API}/api/geometry/gci`, {
      multipart: {
        file: { name: 'open.stl', mimeType: 'model/stl', buffer: Buffer.from('solid open\nendsolid open\n') },
        units: 'm',
      },
      failOnStatusCode: false,
    });
    expect(badMesh.status()).toBe(400);

    const badUnits = await request.post(`${API}/api/geometry/gci`, {
      multipart: {
        file: { name: 'gci-bluff-box.stl', mimeType: 'model/stl', buffer: fixture },
        units: 'furlong',
      },
      failOnStatusCode: false,
    });
    expect(badUnits.status()).toBe(400);
    expect((await badUnits.json()).detail).toMatch(/units/i);

    const startRes = await request.post(`${API}/api/geometry/gci`, {
      multipart: {
        file: { name: 'gci-bluff-box.stl', mimeType: 'model/stl', buffer: fixture },
        units: 'm',
        reference_length_m: '1',
        reference_area_m2: '1',
        moment_center_m: '0 0 0',
        lift_dir: '0 0 1',
        drag_dir: '1 0 0',
        pitch_axis: '0 1 0',
        speed_ms: '10',
        aoa_deg: '4',
        iterations: '20',
      },
    });
    expect(startRes.ok()).toBeTruthy();
    const started = await startRes.json();
    expect(started.kind).toBe('geometry-gci');
    expect(started.mesh_mode).toBe('snappyStl3d');
    expect(started.source.sha256).toBe(sha);
    expect(started.job_id).toBeTruthy();

    let job: Record<string, any> = {};
    for (let attempt = 0; attempt < 240; attempt += 1) {
      const res = await request.get(`${API}/api/jobs/${started.job_id}`);
      expect(res.ok()).toBeTruthy();
      job = await res.json();
      if (job.status === 'completed' || job.status === 'failed') break;
      await new Promise((resolveDelay) => setTimeout(resolveDelay, 500));
    }
    expect(job.status).toBe('completed');
    expect(job.kind).toBe('geometry-gci');
    expect(job.mesh_mode).toBe('snappyStl3d');
    expect(job.source.sha256).toBe(sha);
    expect(job.result).toBeTruthy();
    expect(job.result.mesh_mode).toBe('snappyStl3d');
    expect(job.result.source.sha256).toBe(sha);
    expect(job.result.provenance.label).toMatch(/screening|unverified/i);
    if (!health.solver_available) {
      expect(job.result.synthetic).toBe(true);
      expect(job.result.note).toMatch(/synthetic preview/i);
    } else {
      expect(job.result.synthetic).toBe(false);
    }
  });

  test('geometry GCI API rejects invalid forms and unsafe reference inputs', async ({ request }) => {
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const fixture = readFileSync(resolve('backend/fixtures/gci-bluff-box.stl'));
    const validFile = { name: 'gci-bluff-box.stl', mimeType: 'model/stl', buffer: fixture };

    const missingFile = await request.post(`${API}/api/geometry/gci`, {
      multipart: { units: 'm' },
      failOnStatusCode: false,
    });
    expect(missingFile.status()).toBe(400);
    expect((await missingFile.json()).detail).toMatch(/file/i);

    const missingUnits = await request.post(`${API}/api/geometry/gci`, {
      multipart: { file: validFile },
      failOnStatusCode: false,
    });
    expect(missingUnits.status()).toBe(400);
    expect((await missingUnits.json()).detail).toMatch(/units/i);

    const unsupported = await request.post(`${API}/api/geometry/gci`, {
      multipart: {
        file: { name: 'part.step', mimeType: 'application/step', buffer: Buffer.from('ISO-10303-21;') },
        units: 'm',
      },
      failOnStatusCode: false,
    });
    expect(unsupported.status()).toBe(400);
    expect((await unsupported.json()).detail).toMatch(/unsupported format/i);

    const cases: Array<[Record<string, string>, RegExp]> = [
      [{ iterations: '5' }, /iterations must be between/i],
      [{ speed_ms: '-1' }, /speed_ms/i],
      [{ moment_center_m: 'nan 0 0' }, /finite/i],
      [{ lift_dir: '0 0 1', drag_dir: '0 0 1' }, /parallel/i],
      [{ refinement_box_level: '9' }, /refinement_box_level/i],
      [{ turbulence: 'bogus' }, /turbulence must be/i],
    ];
    for (const [fields, pattern] of cases) {
      const res = await request.post(`${API}/api/geometry/gci`, {
        multipart: { file: validFile, units: 'm', ...fields },
        failOnStatusCode: false,
      });
      expect(res.status(), JSON.stringify(fields)).toBe(400);
      expect((await res.json()).detail, JSON.stringify(fields)).toMatch(pattern);
    }
  });

  test('geometry GCI accepts a closed OBJ upload (light backend)', async ({ request }) => {
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const health = await healthRes.json();
    if (health.solver_available) {
      test.skip(true, 'OBJ synthetic acceptance is covered on the light backend; host solver path is covered by the STL upload');
    }
    const obj = Buffer.from([
      'v 0 0 0', 'v 1 0 0', 'v 1 1 0', 'v 0 1 0',
      'v 0 0 1', 'v 1 0 1', 'v 1 1 1', 'v 0 1 1',
      'f 1 4 3 2', 'f 5 6 7 8', 'f 1 2 6 5',
      'f 2 3 7 6', 'f 3 4 8 7', 'f 4 1 5 8', '',
    ].join('\n'));
    const startRes = await request.post(`${API}/api/geometry/gci`, {
      multipart: {
        file: { name: 'cube.obj', mimeType: 'model/obj', buffer: obj },
        units: 'm',
        speed_ms: '10',
        iterations: '20',
      },
    });
    expect(startRes.ok()).toBeTruthy();
    const started = await startRes.json();
    expect(started.source.format).toBe('obj');
    expect(started.source.sha256).toHaveLength(64);
    let job: Record<string, any> = {};
    for (let attempt = 0; attempt < 40; attempt += 1) {
      const res = await request.get(`${API}/api/jobs/${started.job_id}`);
      job = await res.json();
      if (job.status === 'completed' || job.status === 'failed') break;
      await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
    }
    expect(job.status).toBe('completed');
    expect(job.result.synthetic).toBe(true);
    expect(job.result.source.format).toBe('obj');
    expect(job.result.provenance.label).toMatch(/screening|unverified/i);
  });

  test('recorded ellipsoid fixture is marked verified provenance (light backend)', async ({ request }) => {
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const health = await healthRes.json();
    if (health.solver_available) {
      test.skip(true, 'verified-fixture provenance is checked on the light synthetic path; host solver path is covered by the STL UI run');
    }
    const fixture = readFileSync(resolve('backend/fixtures/gci-ellipsoid.stl'));
    const fixtureManifest = JSON.parse(readFileSync(resolve('backend/fixtures/gci-ellipsoid.manifest.json'), 'utf8'));
    const startRes = await request.post(`${API}/api/geometry/gci`, {
      multipart: {
        file: { name: 'gci-ellipsoid.stl', mimeType: 'model/stl', buffer: fixture },
        units: 'm',
        iterations: '20',
      },
    });
    expect(startRes.ok()).toBeTruthy();
    const started = await startRes.json();
    expect(started.source.sha256).toBe(fixtureManifest.sha256);
    let job: Record<string, any> = {};
    for (let attempt = 0; attempt < 40; attempt += 1) {
      const res = await request.get(`${API}/api/jobs/${started.job_id}`);
      job = await res.json();
      if (job.status === 'completed' || job.status === 'failed') break;
      await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
    }
    expect(job.status).toBe('completed');
    expect(job.result.synthetic).toBe(true);
    expect(job.result.provenance.verified).toBe(true);
    expect(job.result.provenance.label).toMatch(/verified benchmark fixture/i);
  });

  test('browser blocks invalid geometry and explains corrupt uploads', async ({ page, request }, testInfo) => {
    test.setTimeout(180_000);
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const dir = testInfo.outputPath('invalid-geometry');
    mkdirSync(dir, { recursive: true });
    const openMesh = join(dir, 'open.stl');
    writeFileSync(openMesh, 'solid open\nfacet normal 0 0 0\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid open\n');
    const corrupt = join(dir, 'corrupt.stl');
    writeFileSync(corrupt, 'not a valid STL or OBJ file\n');

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 20_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online');
    }
    await page.locator('.hydro-workbench').getByRole('button', { name: 'Solver & report', exact: true }).click();
    const panel = page.locator('.hydro-stl-gci-panel');
    const runButton = panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i });
    await expect(runButton).toBeDisabled();

    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(openMesh);
    await expect(panel).toContainText(/Not watertight/i, { timeout: 30_000 });
    await expect(panel).toContainText(/Geometry must be one closed, outward-oriented component/i);
    await expect(runButton).toBeDisabled();

    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(corrupt);
    await expect(panel.getByRole('alert').first()).toContainText(/STL|empty|parse|invalid|binary/i, { timeout: 30_000 });
    await expect(runButton).toBeDisabled();

    // Re-uploading a valid closed mesh clears the error and enables the run.
    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(resolve('backend/fixtures/gci-bluff-box.stl'));
    await expect(panel).toContainText(/Watertight · 48 triangles/i, { timeout: 30_000 });
    await expect(runButton).toBeEnabled();
  });

  test('reference validation error is shown without starting a job', async ({ page, request }) => {
    test.setTimeout(180_000);
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 20_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online');
    }
    await page.locator('.hydro-workbench').getByRole('button', { name: 'Solver & report', exact: true }).click();
    const panel = page.locator('.hydro-stl-gci-panel');
    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(resolve('backend/fixtures/gci-bluff-box.stl'));
    await expect(panel).toContainText(/Watertight · 48 triangles/i, { timeout: 30_000 });
    await panel.getByLabel('Iterations').fill('5');
    await panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i }).click();
    await expect(panel.getByRole('alert').first()).toContainText(/iterations must be between/i, { timeout: 30_000 });
    await expect(panel.locator('.geometry-gci-result')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i })).toBeEnabled();
  });

  test('backend run rejection is shown in browser and the run button recovers', async ({ page, request }) => {
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 20_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online');
    }
    await page.locator('.hydro-workbench').getByRole('button', { name: 'Solver & report', exact: true }).click();
    const panel = page.locator('.hydro-stl-gci-panel');
    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(resolve('backend/fixtures/gci-bluff-box.stl'));
    await expect(panel).toContainText(/Watertight · 48 triangles/i, { timeout: 30_000 });
    await page.route(`${API}/api/geometry/gci`, (route) => route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'simulated backend overload' }),
    }));
    const runButton = panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i });
    await runButton.click();
    await expect(panel.getByRole('alert').first()).toContainText(/simulated backend overload/i, { timeout: 30_000 });
    await expect(panel.locator('.geometry-gci-result')).toHaveCount(0);
    await expect(runButton).toBeEnabled();
    await page.unroute(`${API}/api/geometry/gci`);
  });

  test('verified fixture and OBJ upload in browser (light backend)', async ({ page, request }, testInfo) => {
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const health = await healthRes.json();
    if (health.solver_available) {
      test.skip(true, 'browser verified-fixture and OBJ checks use the light synthetic backend');
    }
    const dir = testInfo.outputPath('light-browser');
    mkdirSync(dir, { recursive: true });
    const objPath = join(dir, 'cube.obj');
    writeFileSync(objPath, [
      'v 0 0 0', 'v 1 0 0', 'v 1 1 0', 'v 0 1 0',
      'v 0 0 1', 'v 1 0 1', 'v 1 1 1', 'v 0 1 1',
      'f 1 4 3 2', 'f 5 6 7 8', 'f 1 2 6 5',
      'f 2 3 7 6', 'f 3 4 8 7', 'f 4 1 5 8', '',
    ].join('\n'));
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 20_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online');
    }
    await page.locator('.hydro-workbench').getByRole('button', { name: 'Solver & report', exact: true }).click();
    const panel = page.locator('.hydro-stl-gci-panel');
    const fileInput = panel.getByLabel('Geometry file (STL or OBJ)');

    // Recorded benchmark fixture -> verified provenance badge.
    await fileInput.setInputFiles(resolve('backend/fixtures/gci-ellipsoid.stl'));
    await expect(panel).toContainText(/Watertight · 1280 triangles/i, { timeout: 30_000 });
    await panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i }).click();
    await expect(panel).toContainText(/SYNTHETIC PREVIEW · not OpenFOAM/i, { timeout: 30_000 });
    await expect(panel.getByTestId('stl-gci-provenance')).toContainText(/verified benchmark fixture/i);
    await page.screenshot({ path: join(dir, 'verified-fixture.png'), fullPage: false });

    // OBJ upload -> format recorded as obj in the UI result.
    await fileInput.setInputFiles(objPath);
    await expect(panel).toContainText(/Watertight · 12 triangles/i, { timeout: 30_000 });
    await panel.getByLabel('Iterations').fill('20');
    await panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i }).click();
    await expect(panel).toContainText(/SYNTHETIC PREVIEW · not OpenFOAM/i, { timeout: 30_000 });
    await expect(panel.getByTestId('stl-gci-provenance')).toContainText(/screening \/ unverified geometry/i);
    await expect(panel).toContainText(/format obj/i);
  });

  test('hydro upload runs, polls and shows provenance, GCI table and a11y', async ({ page, request }, testInfo) => {
    test.setTimeout(300_000);
    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    const solverAvailable = healthRes.ok() ? Boolean((await healthRes.json()).solver_available) : false;
    const dir = testInfo.outputPath('geometry-gci');
    mkdirSync(dir, { recursive: true });
    const errors: string[] = [];
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()); });
    page.on('pageerror', (error) => errors.push('pageerror: ' + error.message));

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 20_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online; arbitrary geometry GCI needs the local API');
    }
    const workbench = page.locator('.hydro-workbench');
    await workbench.getByRole('button', { name: 'Solver & report', exact: true }).click();
    const panel = page.locator('.hydro-stl-gci-panel');
    await expect(panel).toBeVisible();
    await expect(panel.getByRole('heading', { name: /Arbitrary STL\/OBJ 3D GCI/i })).toBeVisible();

    const fixture = resolve('backend/fixtures/gci-bluff-box.stl');
    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(fixture);
    await expect(panel).toContainText(/Watertight · 48 triangles/i, { timeout: 20_000 });
    await expect(panel).toContainText(/orientation positive/i);
    await expect(panel).toContainText(/sha256/i);
    await panel.getByLabel('Reference length (m)').fill('1');
    await panel.getByLabel('Reference area (m²)').fill('1');
    await panel.getByLabel('Iterations').fill('20');
    await expect(panel).toContainText(/Derived from bounds|Documented defaults|Blank reference values/i);

    await panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i }).click();
    await expect(panel).toContainText(/GCI COMPLETE|GCI INCONCLUSIVE|FAILED/i, { timeout: 240_000 });
    await expect(panel.getByTestId('stl-gci-provenance')).toContainText(/screening \/ unverified geometry/i);
    await expect(panel).toContainText(/source sha256:/i);
    if (solverAvailable) {
      await expect(panel).toContainText(/snappyStl3d · arbitrary STL\/OBJ/i);
      await expect(panel).not.toContainText(/SYNTHETIC PREVIEW · not OpenFOAM/i);
      expect(await panel.locator('tbody tr').count()).toBe(3);
      await expect(panel).toContainText(/Mesh|Fail/);
    } else {
      await expect(panel).toContainText(/SYNTHETIC PREVIEW · not OpenFOAM/i);
    }
    await panel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, 'geometry-gci-result.png'), fullPage: false });

    const a11y = await new AxeBuilder({ page }).include('.hydro-stl-gci-panel').analyze();
    expect(seriousOrCritical(a11y.violations, page.url())).toEqual([]);
    expect(errors.filter((error) => !BENIGN.test(error))).toEqual([]);
    const panelOverflow = await panel.evaluate((el) => el.scrollWidth - el.clientWidth);
    expect(panelOverflow).toBeLessThanOrEqual(2);

    // Changing units clears the stale result while re-validating the source.
    await panel.getByLabel('Geometry units').selectOption('cm');
    await expect(panel.locator('.geometry-gci-result')).toHaveCount(0);
    await expect(panel).toContainText(/Watertight · 48 triangles/i, { timeout: 30_000 });
  });
});
