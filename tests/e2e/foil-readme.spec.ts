import { test, expect } from '@playwright/test';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const HOME = BASE + '/';

test.describe('synced README and one-command quick start', () => {
  test('README renders README.md content with TOC, copy buttons, media, and quick-start diagnostics', async ({ page }) => {
    test.setTimeout(180_000);
    await page.goto(HOME, { waitUntil: 'load' });

    await expect(page.getByRole('link', { name: 'Start', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Start here: one command, three browser actions' })).toBeVisible();
    await expect(page.locator('#quickstart')).toContainText('bash scripts/start-local.sh --open');
    await expect(page.getByRole('button', { name: 'Copy command' })).toBeVisible();
    await expect(page.locator('.quickstart-diagnostics summary')).toContainText(
      'Where every message appears (EVENT / ERROR / SYSTEM / APP)',
    );
    await page.locator('.quickstart-diagnostics summary').click();
    await expect(page.locator('.quickstart-diagnostics')).toContainText('logs/local-stack-<utc>-<pid>.jsonl');
    await expect(page.locator('.quickstart-diagnostics')).toContainText('watch-finite-wing-gci.sh');

    await expect(page.locator('#readme .readme-source')).toContainText('Rendered directly from README.md');
    const body = page.locator('#readme .readme-body');
    await expect(body).toContainText('Where we are now');
    await expect(body).toContainText('How we got here');
    await expect(body).toContainText('How to use');
    await expect(body).toContainText('Exactly how to use');
    await expect(body).toContainText('Synced README + quick start (2026-12-29)');
    await expect(body).not.toContainText("WHAT'S NEW (2026-12-07)");

    await expect(page.locator('#readme .readme-quick-jump a[href="#readme-where-we-are-now"]')).toBeVisible();
    await expect(page.locator('#readme .readme-quick-jump a[href="#readme-how-to-use"]')).toBeVisible();
    await expect(page.locator('#readme .readme-quick-jump a[href="#readme-how-we-got-here"]')).toBeVisible();
    await expect(page.locator('#readme .readme-toc summary')).toContainText('On this page');
    await page.locator('#readme .readme-toc summary').click();
    await expect(page.locator('#readme .readme-toc a[href="#readme-where-we-are-now"]')).toBeVisible();
    await expect(page.locator('#readme .readme-toc a[href="#readme-how-to-use"]')).toBeVisible();
    await expect(page.locator('#readme .readme-toc a[href="#readme-how-we-got-here"]')).toBeVisible();

    await expect(body.locator('a[href*="/media/foil-cfd-3dbenchy-e2e.mp4"]').first()).toBeVisible();
    await expect(body.locator('a[href*="/media/foil-cfd-3dbenchy-flow.mp4"]').first()).toBeVisible();
    await expect(body).toContainText('Solved flow-field visualisation (3DBenchy level 3)');
    expect(await body.locator('figure.readme-video-figure video').count()).toBeGreaterThanOrEqual(2);
    expect(await body.locator('img.readme-img').count()).toBeGreaterThan(20);
    expect(await body.locator('table.readme-table').count()).toBeGreaterThan(5);
    expect(await body.locator('button.copy-btn').count()).toBeGreaterThan(10);
    await expect(body.locator('h3#readme-where-we-are-now')).toBeVisible();
    await expect(body.locator('h3#readme-how-we-got-here')).toBeVisible();
    await expect(body.locator('h3#readme-how-to-use')).toBeVisible();
  });
});
