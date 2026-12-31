import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HOME = BASE + '/';

const TINY_STL = `solid cube
facet normal 0 0 1
outer loop
vertex 0 0 0
vertex 1 0 0
vertex 0 1 0
endloop
endfacet
endsolid cube
`;

test.describe('in-app media players and 3D file viewer', () => {
  test('seven video players are exposed and a local STL renders in the 3D player', async ({ page, request }) => {
    test.setTimeout(180_000);
    await page.goto(HOME, { waitUntil: 'load' });

    await expect(page.getByRole('link', { name: 'Demos', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Demos & 3D files', exact: true })).toBeVisible();

    const videos = page.locator('#media video');
    await expect(videos).toHaveCount(7);

    const srcs: string[] = [];
    for (let i = 0; i < 7; i += 1) {
      const video = videos.nth(i);
      await expect(video).toHaveAttribute('controls', '');
      const src = await video.locator('source').getAttribute('src');
      expect(src).toBeTruthy();
      srcs.push(src!);
    }

    expect(srcs.some((src) => src.endsWith('/media/foil-cfd-3dbenchy-e2e.mp4'))).toBeTruthy();
    expect(srcs.some((src) => src.endsWith('/media/foil-cfd-3dbenchy-flow.mp4'))).toBeTruthy();
    expect(srcs.some((src) => src.endsWith('/media/foil-cfd-3dbenchy-flow-viewer.mp4'))).toBeTruthy();
    expect(srcs.some((src) => src.endsWith('/media/foil-cfd-ux-audit.mp4'))).toBeTruthy();
    expect(srcs.some((src) => src.endsWith('/media/foil-cfd-study-walkthrough.mp4'))).toBeTruthy();

    const benchy = page.locator('#media video[data-video-id="benchy"]');
    expect(await benchy.evaluate((video: HTMLVideoElement) => video.muted)).toBe(true);
    await benchy.scrollIntoViewIfNeeded();
    await page.getByRole('button', { name: /Play 3DBenchy arbitrary STL/ }).click();
    await expect.poll(
      () => benchy.evaluate((video: HTMLVideoElement) => !video.paused),
      { timeout: 15_000 },
    ).toBe(true);
    await benchy.focus();
    await page.keyboard.press('Space');
    await expect.poll(
      () => benchy.evaluate((video: HTMLVideoElement) => video.paused),
      { timeout: 15_000 },
    ).toBe(true);
    await expect(page.getByRole('button', { name: /Play 3DBenchy arbitrary STL/ })).toBeVisible();

    for (const src of srcs) {
      const response = await request.get(new URL(src, BASE + '/').toString());
      expect(response.status(), src).toBe(200);
      expect(response.headers()['content-type'] || '').toContain('video/mp4');
    }

    const playback = await page.evaluate(async (baseUrl) => {
      const results: Array<{ src: string; status: string; error: string | null }> = [];
      for (const video of Array.from(document.querySelectorAll<HTMLVideoElement>('#media video'))) {
        const src = video.querySelector('source')?.src || '';
        video.muted = true;
        video.preload = 'auto';
        video.src = src;
        const result = await new Promise<{ status: string; error: string | null }>((resolve) => {
          let done = false;
          const finish = (status: string) => {
            if (done) return;
            done = true;
            resolve({ status, error: video.error ? `${video.error.code}:${video.error.message}` : null });
          };
          video.addEventListener('loadeddata', () => finish('loadeddata'), { once: true });
          video.addEventListener('error', () => finish('error'), { once: true });
          setTimeout(() => finish('timeout'), 15_000);
          video.load();
        });
        results.push({ src: src.replace(baseUrl, ''), ...result });
      }
      return results;
    }, BASE);
    for (const item of playback) {
      expect(item.status, `${item.src} ${item.error ?? ''}`).toBe('loadeddata');
    }

    const fileInput = page.locator('#media-3d-file');
    await expect(fileInput).toHaveAttribute('accept', /\.stl/);
    await fileInput.setInputFiles({
      name: 'cube.stl',
      mimeType: 'model/stl',
      buffer: Buffer.from(TINY_STL),
    });

    await expect(page.locator('.media-3d-status')).toContainText('cube.stl');
    await expect(page.locator('.media-3d-error')).toHaveCount(0);
  });

  test('STEP/STP file tessellates locally in the 3D player', async ({ page }) => {
    test.setTimeout(180_000);
    await page.goto(HOME, { waitUntil: 'load' });

    const fileInput = page.locator('#media-3d-file');
    await expect(fileInput).toHaveAttribute('accept', /\.step/);
    await expect(fileInput).toHaveAttribute('accept', /\.stp/);
    await fileInput.setInputFiles({
      name: 'cube.stp',
      mimeType: 'model/step',
      buffer: readFileSync('tests/fixtures/cube.stp'),
    });

    await expect(page.locator('.media-3d-status')).toContainText('cube.stp', { timeout: 90_000 });
    await expect(page.locator('.media-3d-status')).not.toContainText('Loading 3D file');
    await expect(page.locator('.media-3d-error')).toHaveCount(0);
    await expect(page.locator('.media-3d-stage')).toBeVisible();
  });

  test('sidebar STEP upload streams diagnostics and 3DBenchy uses solved streamlines', async ({ page }) => {
    test.setTimeout(180_000);
    await page.goto(HOME, { waitUntil: 'load' });
    await page.locator('.nav-burger').first().click();
    const input = page.locator('.app-sidebar input[type=file]');
    await input.setInputFiles({
      name: 'cube.stp',
      mimeType: 'model/step',
      buffer: readFileSync('tests/fixtures/cube.stp'),
    });

    await expect(page.locator('.upload-what')).toContainText("What's really happening", { timeout: 15_000 });
    await expect(page.locator('.upload-drop')).toContainText(/Loading cube\.stp/, { timeout: 15_000 });
    await expect(page.locator('.upload-drop')).toContainText(/ETA/, { timeout: 15_000 });
    await expect(page.locator('.upload-progress')).toHaveAttribute('aria-valuenow', /[0-9]+/, { timeout: 15_000 });
    await expect(page.locator('.upload-what')).toContainText('[SYSTEM]', { timeout: 15_000 });
    await expect(page.locator('.upload-what')).toContainText('SketchForge-3D CAD editor is optional', { timeout: 15_000 });
    await expect(page.locator('.upload-what')).toContainText('[EVENT]', { timeout: 15_000 });
    await expect(page.locator('.upload-live-status')).toHaveCount(0);

    await expect(page.locator('.upload-status')).toContainText('cube.stp', { timeout: 90_000 });
    const what = page.locator('.upload-what');
    await expect(what).toContainText('OpenCASCADE WebAssembly ready');
    await expect(what).toContainText('watertightness check supports STL/OBJ');
    await expect(page.locator('.upload-error')).toHaveCount(0);

    await input.setInputFiles({
      name: '3dbenchy.stl',
      mimeType: 'model/stl',
      buffer: Buffer.from(TINY_STL),
    });
    await expect(page.locator('.upload-status')).toContainText('3dbenchy.stl', { timeout: 30_000 });
    await expect(what).toContainText('STL/OBJ preview parses locally');
    await expect(what).not.toContainText('STEP preview uses local OpenCASCADE');
    await expect(page.locator('.flow-source-note')).toContainText(/actual OpenFOAM simpleFoam level-3 streamlines/i, { timeout: 15_000 });
    await expect(page.locator('.app-sidebar .toggle-label')).toContainText(/OpenFOAM level-3 streamlines/i);
  });

  test('matched solved job loads per-model hero streamlines', async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto(HOME, { waitUntil: 'load' });
    const badge = page.locator('.backend-badge .solver-label');
    await expect(badge).not.toContainText(/Checking local solver/i, { timeout: 15_000 });
    const badgeLabel = await badge.innerText().catch(() => '');
    if (!/Live solver/.test(badgeLabel)) {
      test.skip(true, 'local backend required for /api/flow-match');
    }
    const jobId = '20a4ac9b-e12c-438c-baad-a8283e62dc71';
    const flowJson = readFileSync('public/demo/benchy-flow-streamlines.json', 'utf8');
    let matchRequested = false;
    let streamlinesRequested = false;
    await page.route('**/api/flow-match*', async (route) => {
      matchRequested = true;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          job_id: jobId,
          kind: 'geometry-gci',
          source: { filename: 'matched.stl', sha256: 'a'.repeat(64) },
          streamlines_url: `/api/jobs/${jobId}/streamlines.json`,
        }),
      });
    });
    await page.route(`**/api/jobs/${jobId}/streamlines.json`, async (route) => {
      streamlinesRequested = true;
      await route.fulfill({ status: 200, contentType: 'application/json', body: flowJson });
    });

    await page.locator('.nav-burger').first().click();
    await page.locator('.app-sidebar input[type=file]').setInputFiles({
      name: 'matched.stl',
      mimeType: 'model/stl',
      buffer: Buffer.from(TINY_STL),
    });
    await expect(page.locator('.upload-status')).toContainText('matched.stl', { timeout: 30_000 });
    await expect(page.locator('.upload-what')).toContainText(/matched solved geometry-gci job 20a4ac9b/i, { timeout: 15_000 });
    await expect(page.locator('.app-sidebar .toggle-label')).toContainText(/solved streamlines · job 20a4ac9b/i);
    await expect(page.locator('.flow-source-note')).toContainText(/Per-model solved OpenFOAM streamlines from job 20a4ac9b/i);
    await expect.poll(() => matchRequested && streamlinesRequested, { timeout: 15_000 }).toBe(true);
  });
});
