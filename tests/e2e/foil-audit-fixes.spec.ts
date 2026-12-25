import { test, expect } from '@playwright/test';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HOME = BASE + '/';
const HYDRO = BASE + '/hydro.html';

test.describe('audit fixes', () => {
  test('local root serves the app directly instead of redirecting', async ({ page }) => {
    const rootUrl = process.env.PLAYWRIGHT_ROOT_URL?.trim();
    test.skip(!rootUrl, 'set PLAYWRIGHT_ROOT_URL to verify serve_local root serving');
    const response = await page.goto(rootUrl!, { waitUntil: 'load' });
    expect(response?.status()).toBe(200);
    await expect(page).toHaveTitle(/FOIL\.CFD/);
    await expect(page.locator('.hero-section canvas').first()).toBeVisible({ timeout: 20_000 });
  });

  test('hero canvas lets the wheel scroll the page instead of trapping it', async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(HOME, { waitUntil: 'load' });
    const canvas = page.locator('.hero-section canvas').first();
    await expect(canvas).toBeVisible({ timeout: 20_000 });
    const box = (await canvas.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.wheel(0, 500);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  });

  test('hydro canvas lets the wheel scroll the page instead of trapping it', async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(HYDRO, { waitUntil: 'load' });
    const canvas = page.locator('canvas').first();
    await expect(canvas).toBeVisible({ timeout: 30_000 });
    const box = (await canvas.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.wheel(0, 500);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  });

  test('phone drawer uses a usable width and controls have accessible names', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(HOME, { waitUntil: 'load' });
    await page.locator('#nav-burger').click();
    const sidebar = page.locator('#app-sidebar');
    await expect(sidebar).toHaveClass(/open/);
    const box = (await sidebar.boundingBox())!;
    expect(box.width).toBeGreaterThanOrEqual(240);
    expect(box.width).toBeLessThanOrEqual(390);
    await expect(page.getByLabel('Pitch (Z)')).toBeVisible();
    await expect(page.getByLabel('Yaw (Y)')).toBeVisible();
    await expect(page.getByLabel('Roll (X)')).toBeVisible();
    await expect(page.getByRole('combobox', { name: 'NACA airfoil preset' })).toBeVisible();
  });

  test('Lab nav anchor leaves the overview/lab tabs visible below the sticky header', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(HOME, { waitUntil: 'load' });
    await page.locator('.nav-link', { hasText: /^Lab$/ }).click();
    await page.waitForTimeout(500);
    const nav = (await page.locator('.nav-bar').boundingBox())!;
    const tabs = (await page.locator('.hero-tabs').boundingBox())!;
    expect(tabs.y).toBeGreaterThanOrEqual(nav.y + nav.height - 1);
  });

  test('switching tabs keeps the lab mounted and does not refetch the dataset', async ({ page }) => {
    test.setTimeout(150_000);
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(HOME, { waitUntil: 'load' });
    await page.getByRole('tab', { name: '3D Lab' }).click();
    await expect(page.locator('#cfd')).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('.cfd-vtk-head')).toContainText(/\d+ pts/, { timeout: 30_000 });
    let datasetFetches = 0;
    page.on('request', (req) => {
      if (req.url().includes('surface.vtp')) datasetFetches += 1;
    });
    await page.getByRole('tab', { name: 'Overview' }).click();
    await expect(page.locator('#hero-panel-overview')).toBeVisible();
    await page.getByRole('tab', { name: '3D Lab' }).click();
    await expect(page.locator('#cfd')).toBeVisible();
    await page.waitForTimeout(600);
    expect(datasetFetches).toBe(0);
  });
});
