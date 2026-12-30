import { test, expect } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:4174/foil-cfd-site').replace(/\/$/, '');
const API = (process.env.FOIL_API || 'http://127.0.0.1:8002').replace(/\/$/, '');
const JOB = process.env.FLOW_JOB_ID || '20a4ac9b-e12c-438c-baad-a8283e62dc71';

test.use({ video: { mode: 'on', size: { width: 1440, height: 900 } } });

test.describe('solved GCI flow-field viewer', () => {
  test.skip(
    process.env.FLOW_VIEWER_E2E !== '1',
    'set FLOW_VIEWER_E2E=1 to run the Chrome flow-field walkthrough',
  );

  test('loads 3DBenchy level-3 flow, rotates, zooms and probes', async ({ page, request }, testInfo) => {
    test.setTimeout(300_000);
    const dir = testInfo.outputPath('flow-viewer');
    mkdirSync(dir, { recursive: true });
    const errors: string[] = [];
    page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()); });
    page.on('pageerror', (error) => errors.push('pageerror: ' + error.message));

    const health = await request.get(`${API}/api/health`, { failOnStatusCode: false });
    if (!health.ok()) test.skip(true, `backend not reachable at ${API}`);
    const flow = await request.get(`${API}/api/jobs/${JOB}/flow.vtp`, { failOnStatusCode: false });
    expect(flow.status(), 'flow.vtp endpoint').toBe(200);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${BASE}/?job=${JOB}#cfd`, { waitUntil: 'load' });

    const toggle = page.locator('.cfd-dataset-toggle');
    await expect(toggle).toBeVisible({ timeout: 120_000 });
    const status = page.locator('.cfd-vtk-statusline');
    await expect(status).toContainText(/3899 pts/, { timeout: 120_000 });
    await page.screenshot({ path: join(dir, '01-flow-lab-surface.png') });

    await page.getByRole('button', { name: 'Flow field slice', exact: true }).click();
    await expect(status).toContainText(/2540 pts/, { timeout: 120_000 });
    await expect(status).toContainText(/field=U/, { timeout: 120_000 });
    await expect(page.locator('.cfd-vtk-legend-name')).toContainText(/Umag|\|U\|/i);
    await page.screenshot({ path: join(dir, '02-flow-lab-slice.png') });

    await page.getByRole('button', { name: 'Velocity vectors', exact: true }).click();
    await expect(page.locator('.cfd-vectors-note')).toBeVisible();
    await page.screenshot({ path: join(dir, '03-flow-lab-vectors.png') });

    const canvas = page.locator('.cfd-vtk-canvas');
    const box = await canvas.boundingBox();
    expect(box).not.toBeNull();
    if (box) {
      await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.5);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width * 0.62, box.y + box.height * 0.44, { steps: 12 });
      await page.mouse.up();
    }
    await canvas.focus();
    await page.keyboard.press('+');
    await page.keyboard.press('+');
    await page.waitForTimeout(400);
    await page.screenshot({ path: join(dir, '04-flow-lab-rotated-zoomed.png') });

    await page.getByRole('button', { name: 'Probe station' }).click();
    await expect(page.locator('.cfd-probe')).toBeVisible();
    await expect(page.locator('.cfd-probe-table')).toContainText(/Probe sample/);
    await page.screenshot({ path: join(dir, '05-flow-lab-probe.png') });

    await page.locator('.cfd-lab-field select').selectOption('p');
    await expect(status).toContainText(/field=p/, { timeout: 60_000 });
    await page.screenshot({ path: join(dir, '06-flow-lab-pressure.png') });

    expect(errors.filter((e) => !/favicon|ResizeObserver/i.test(e))).toEqual([]);
  });
});
