import { createRequire } from 'module';
import fs from 'fs';

const require = createRequire(import.meta.url);
const { chromium } = require('@playwright/test');

const [rawBase, chromePath, tmpDir, shotsDir] = process.argv.slice(2);
const base = rawBase.endsWith('/') ? rawBase : rawBase + '/';
const browser = await chromium.launch({
  executablePath: chromePath,
  headless: false,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--no-first-run'],
});
const context = await browser.newContext({
  viewport: { width: 1280, height: 800 },
  acceptDownloads: true,
  recordVideo: { dir: tmpDir, size: { width: 1280, height: 800 } },
});
const page = await context.newPage();
page.setDefaultTimeout(30000);
await page.goto(base + 'hydro.html', { waitUntil: 'load' });
await page.locator('.hydro-workbench').waitFor();
const workbench = page.locator('.hydro-workbench');
const guide = page.locator('.hydro-intent-guide');
await guide.waitFor();
await page.waitForTimeout(800);
await guide.getByRole('radio', { name: /^High-Speed Racing T-Foil/ }).check();
await page.waitForTimeout(700);
await guide.getByRole('radio', { name: /^Maximize cruise efficiency/ }).check();
await page.waitForTimeout(600);
await guide.getByRole('radio', { name: /^e-Foil Cruiser/ }).check();
await guide.getByRole('radio', { name: /^Clear lift, drag and cavitation/ }).check();
await guide.getByRole('radio', { name: /^Screening report \+ envelope/ }).check();
await page.waitForTimeout(900);
await workbench.getByRole('button', { name: 'Review geometry' }).click();
await page.waitForTimeout(800);
await workbench.getByRole('button', { name: 'Compute envelope' }).click();
await page.waitForTimeout(1000);
await workbench.getByRole('button', { name: 'Prepare solver & report' }).click();
await page.waitForTimeout(1000);
const download = page.waitForEvent('download');
await workbench.getByRole('button', { name: 'Download report (HTML)' }).click();
const reportPath = tmpDir + '/study-report.html';
await (await download).saveAs(reportPath);
await workbench.getByRole('link', { name: 'Open 3D Lab with study inputs' }).click();
await page.waitForSelector('.cfd-study-banner', { timeout: 30000 });
await page.locator('.cfd-study-deliverable').scrollIntoViewIfNeeded();
await page.locator('.cfd-study-report summary').click();
await page.waitForTimeout(1200);
const videoPath = await page.video().path();
fs.writeFileSync(tmpDir + '/video-path.txt', videoPath + '\n');
const reportPage = await context.newPage();
await reportPage.goto('file://' + reportPath, { waitUntil: 'load' });
await reportPage.screenshot({ path: shotsDir + '/report-preview.png', fullPage: false });
await reportPage.waitForTimeout(600);
await context.close();
await browser.close();
console.log('recorded', videoPath);
process.exit(0);
