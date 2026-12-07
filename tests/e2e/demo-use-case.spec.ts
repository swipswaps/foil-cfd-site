import { test, expect } from '@playwright/test';

/**
 * Recorded walkthroughs for the README. These are not part of the CI gate; run
 * them against the same-origin local server so the live solve is real:
 *
 *   bash scripts/serve-local.sh --port 4399
 *   PLAYWRIGHT_BASE_URL=http://127.0.0.1:4399/foil-cfd-site \
 *     npx playwright test tests/e2e/demo-use-case.spec.ts --project=desktop-chrome
 *
 * Video is forced on for this file; scripts/record-demo.sh converts the webm
 * output to docs/media/*.mp4.
 */

const BASE = (
  process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:4399/foil-cfd-site'
).replace(/\/$/, '');
const HOME = BASE + '/';

test.use({ video: { mode: 'on', size: { width: 1280, height: 720 } } });

async function pause(page: import('@playwright/test').Page, ms = 900) {
  await page.waitForTimeout(ms);
}

test.describe('recorded use cases', () => {
  test('guide walkthrough', async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto(HOME, { waitUntil: 'load' });
    await expect(page.getByRole('heading', { name: /How to use every tool/i })).toBeVisible({ timeout: 15_000 });
    await page.locator('#guide').scrollIntoViewIfNeeded();
    await pause(page, 1_200);

    const filter = page.locator('#guide').getByLabel('Filter the guide');
    await filter.fill('probe');
    await pause(page, 1_400);
    await filter.fill('');
    await pause(page, 700);

    await page.locator('#guide-run').scrollIntoViewIfNeeded();
    await pause(page, 1_400);
    await page.locator('#guide-concepts').scrollIntoViewIfNeeded();
    await pause(page, 1_600);

    // Open the sidebar so the clip ends on the live tools.
    await page.locator('.nav-burger').first().click();
    await expect(page.locator('.app-sidebar')).toHaveClass(/open/, { timeout: 5_000 });
    await pause(page, 1_800);
  });

  test('live solve walkthrough', async ({ page }) => {
    test.setTimeout(240_000);
    await page.goto(HOME, { waitUntil: 'load' });
    const badge = page.locator('.backend-badge').first();
    await expect(badge).toContainText(/Live solver|Static demo/i, { timeout: 20_000 });
    const online = (await badge.getByText(/Live solver/i).count()) > 0;
    if (!online) test.skip(true, 'live walkthrough needs the same-origin server + backend');
    await pause(page, 900);

    await page.getByRole('tab', { name: /3D Lab/i }).first().click();
    await page.locator('#cfd').scrollIntoViewIfNeeded();
    await pause(page, 900);

    await page.locator('.nav-burger').first().click();
    await expect(page.locator('.app-sidebar')).toHaveClass(/open/, { timeout: 5_000 });
    await pause(page, 600);
    const caseSelect = page.locator('.cfd-case-picker select');
    if (await caseSelect.count()) {
      await caseSelect.selectOption('naca0012');
      await pause(page, 600);
    }

    const solve = page.getByRole('button', { name: /Run live solve/i }).first();
    await solve.click();
    await pause(page, 1_200);
    await expect(page.locator('.cfd-job-status')).toContainText(/completed|failed/i, { timeout: 180_000 });
    await pause(page, 1_200);

    await page.locator('.sidebar-close').click();
    await page.locator('.cfd-lab-grid').scrollIntoViewIfNeeded();
    await pause(page, 1_200);

    const canvas = page.locator('.cfd-vtk-canvas').first();
    const box = await canvas.boundingBox();
    if (box) {
      await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      await pause(page, 1_200);
    }
    await page.locator('.cfd-probe-table').scrollIntoViewIfNeeded();
    await pause(page, 1_400);
  });
});
