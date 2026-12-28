import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync } from 'node:fs';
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

test.use({ video: { mode: 'on', size: { width: 1440, height: 900 } } });

test.describe('3DBenchy end-to-end walkthrough', () => {
  test.skip(
    process.env.BENCHY_E2E !== '1',
    'set BENCHY_E2E=1 to run the 3DBenchy computer-use walkthrough',
  );

  test('upload, validate, configure, run, poll and report 3DBenchy', async ({ page, request }, testInfo) => {
    test.setTimeout(1_200_000);
    const dir = testInfo.outputPath('benchy-e2e');
    mkdirSync(dir, { recursive: true });
    const errors: string[] = [];
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()); });
    page.on('pageerror', (error) => errors.push('pageerror: ' + error.message));

    const healthRes = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!healthRes.ok()) test.skip(true, `backend not reachable at ${API}`);
    const health = await healthRes.json();
    const solverAvailable = Boolean(health.solver_available);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    await page.waitForFunction(
      () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
      null,
      { timeout: 20_000 },
    );
    if (!(await page.getByText(/Live solver|Backend online/).count())) {
      test.skip(true, 'backend not online; 3DBenchy walkthrough needs the local API');
    }

    const workbench = page.locator('.hydro-workbench');
    await workbench.getByRole('button', { name: 'Solver & report', exact: true }).click();
    const panel = page.locator('.hydro-stl-gci-panel');
    await expect(panel).toBeVisible();
    await panel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '01-lab-solver-report.png'), fullPage: false });

    // Units first, then upload so the browser validates the 3DBenchy STL once.
    await panel.getByLabel('Geometry units').selectOption('mm');
    const fixture = resolve('backend/fixtures/3dbenchy.stl');
    const fixtureBytes = readFileSync(fixture);
    const fixtureManifest = JSON.parse(readFileSync(resolve('backend/fixtures/3dbenchy.manifest.json'), 'utf8'));
    const fixtureSha = createHash('sha256').update(fixtureBytes).digest('hex');
    expect(fixtureSha).toBe(fixtureManifest.repaired_sha256);
    await panel.getByLabel('Geometry file (STL or OBJ)').setInputFiles(fixture);
    await expect(panel).toContainText(/Watertight · 225106 triangles/i, { timeout: 180_000 });
    await expect(panel).toContainText(/1 component · orientation positive/i);
    await panel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '02-3dbenchy-validated.png'), fullPage: false });

    // Configure the low-Re laminar 3DBenchy screening run. A 0.02 m reference
    // length tightens the box so the 60 mm boat spans several background cells.
    await panel.getByLabel('Reference length (m)').fill('0.02');
    await panel.getByLabel('Geometry GCI turbulence model').selectOption('laminar');
    await panel.getByLabel('Speed (m/s)').fill('0.01');
    await panel.getByLabel('Angle of attack (deg)').fill('4');
    await panel.getByLabel('Iterations').fill('20');
    await panel.getByLabel('Body refinement box level').fill('2');
    await panel.getByLabel('Extract sharp surface features').uncheck();
    await page.screenshot({ path: join(dir, '03-3dbenchy-config.png'), fullPage: false });

    await panel.getByRole('button', { name: /Run STL\/OBJ 3D GCI/i }).click();
    await expect(panel.locator('.geometry-gci-progress')).toContainText(
      /Queued|level|blockMesh|snappy|Running/i,
      { timeout: 120_000 },
    );
    await page.screenshot({ path: join(dir, '04-3dbenchy-running.png'), fullPage: false });

    await expect(panel).toContainText(/GCI COMPLETE|GCI INCONCLUSIVE|FAILED/i, { timeout: 1_000_000 });
    await expect(panel).not.toContainText(/^FAILED/i);
    await expect(panel.getByTestId('stl-gci-provenance')).toContainText(/screening \/ unverified geometry/i);
    await expect(panel).toContainText(new RegExp(fixtureManifest.repaired_sha256, 'i'));
    if (solverAvailable) {
      await expect(panel).toContainText(/snappyStl3d · arbitrary STL\/OBJ/i);
      await expect(panel).not.toContainText(/SYNTHETIC PREVIEW · not OpenFOAM/i);
      expect(await panel.locator('tbody tr').count()).toBe(3);
    } else {
      await expect(panel).toContainText(/SYNTHETIC PREVIEW · not OpenFOAM/i);
    }
    await panel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '05-3dbenchy-result-top.png'), fullPage: false });
    const result = panel.locator('.geometry-gci-result');
    await result.scrollIntoViewIfNeeded();
    await page.screenshot({ path: join(dir, '06-3dbenchy-result-table.png'), fullPage: false });

    const a11y = await new AxeBuilder({ page }).include('.hydro-stl-gci-panel').analyze();
    const serious = a11y.violations
      .filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
      .map((violation) => `${violation.id}(${violation.nodes.length})`);
    expect(serious).toEqual([]);
    expect(errors.filter((error) => !BENIGN.test(error))).toEqual([]);
  });
});
