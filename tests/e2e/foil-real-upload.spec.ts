import { test, expect } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HOME = BASE + '/';
const REAL_STL = process.env.FOIL_BENCHY_STL;

test.describe('real backend per-model streamline upload', () => {
  test('solved STL upload matches flow-match and loads its streamlines', async ({ page }) => {
    test.skip(!REAL_STL || !existsSync(REAL_STL), 'set FOIL_BENCHY_STL to a solved STL to run this live check');
    test.setTimeout(240_000);
    await page.goto(HOME, { waitUntil: 'load' });

    const badge = page.locator('.backend-badge .solver-label');
    await expect(badge).not.toContainText(/Checking local solver/i, { timeout: 15_000 });
    const badgeLabel = await badge.innerText().catch(() => '');
    if (!/Live solver/.test(badgeLabel)) {
      test.skip(true, 'local backend required for real /api/flow-match');
    }

    const matchPromise = page.waitForResponse(
      (res) => res.url().includes('/api/flow-match?sha256=') && res.status() === 200,
      { timeout: 180_000 },
    );
    const streamPromise = page.waitForResponse(
      (res) => res.url().includes('/api/jobs/') && res.url().includes('/streamlines.json') && res.status() === 200,
      { timeout: 180_000 },
    );

    await page.locator('.nav-burger').first().click();
    const sidebar = page.locator('.app-sidebar');
    // Backend job sources are stored as source/body.stl; upload under the
    // solved job's display name so the UI status/transcript show 3dbenchy.stl.
    await sidebar.locator('input[type=file]').setInputFiles({
      name: '3dbenchy.stl',
      mimeType: 'model/stl',
      buffer: readFileSync(REAL_STL!),
    });
    await expect(sidebar.locator('.upload-status')).toContainText('3dbenchy.stl', { timeout: 180_000 });
    await expect(sidebar.locator('.upload-what')).toContainText('STL/OBJ preview parses locally');
    await expect(sidebar.locator('.upload-what')).not.toContainText('STEP preview uses local OpenCASCADE');

    const note = sidebar.locator('.flow-source-note');
    await expect(note).toContainText(/Per-model solved OpenFOAM streamlines from job /i, { timeout: 180_000 });

    const match = await (await matchPromise).json() as {
      matched?: boolean;
      job_id?: string;
      streamlines_url?: string;
    };
    expect(match.matched).toBe(true);
    expect(match.job_id).toBeTruthy();
    expect(match.streamlines_url).toContain(match.job_id!);
    await expect(note).toContainText(match.job_id!);

    const streamResponse = await streamPromise;
    expect(streamResponse.url()).toContain(match.streamlines_url!);
    expect(streamResponse.status()).toBe(200);

    const toggle = sidebar.locator('.toggle-label').first();
    if (!/solved streamlines/i.test(await toggle.innerText())) {
      await sidebar.locator('.toggle-row input[type=checkbox]').first().check();
    }
    await expect(toggle).toContainText(`solved streamlines · job ${match.job_id!.slice(0, 8)}`);
    await expect(sidebar.locator('.upload-what')).toContainText(`matched solved geometry-gci job ${match.job_id!.slice(0, 8)}`);
  });
});
