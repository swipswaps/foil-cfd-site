#!/usr/bin/env node
// verify-real-upload.mjs — prove the real per-model streamline upload path.
//
// Why: the e2e suite mocks /api/flow-match and /streamlines.json so CI can run
// offline. That proves the React wiring, not the live backend match. This
// script drives a real browser against a same-origin local server, uploads a
// real solved STL, and asserts the real flow-match + streamlines responses.
//
// Usage:
//   node scripts/verify-real-upload.mjs
//   FOIL_BENCHY_STL=/path/to/3dbenchy.stl node scripts/verify-real-upload.mjs
//
// Env:
//   FOIL_BASE_URL     default http://127.0.0.1:4482/foil-cfd-site
//   FOIL_BENCHY_STL   optional override; default auto-discovers a completed
//                     local backend job's source/body.stl (3DBenchy) or
//                     tests/fixtures/3dbenchy.stl
//   FOIL_SCREENSHOT   default /tmp/foil-real-upload.png
//   FOIL_CHROME_PATH  optional real Chrome executable (default Playwright bundled)
//   FOIL_TIMEOUT_MS   default 180000 (11 MB STL parse + browser hash + software WebGL)
//
// Exits 0 only when the live flow-match returns matched=true, the real
// streamlines.json returns 200, and the sidebar shows the solved-job labels.

import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { stat } from 'node:fs/promises';
import { chromium } from 'playwright';

const base = (process.env.FOIL_BASE_URL || 'http://127.0.0.1:4482/foil-cfd-site').replace(/\/$/, '');
const screenshotPath = process.env.FOIL_SCREENSHOT || '/tmp/foil-real-upload.png';
const timeoutMs = Number(process.env.FOIL_TIMEOUT_MS || '180000');
const started = Date.now();

function discoverSolvedStl() {
  if (process.env.FOIL_BENCHY_STL) {
    return { path: process.env.FOIL_BENCHY_STL, source: 'FOIL_BENCHY_STL' };
  }
  const candidates = ['tests/fixtures/3dbenchy.stl', '/tmp/foil-backend-host-exh/fixtures/3dbenchy.stl'];
  const jobsDir = 'backend/jobs';
  if (existsSync(jobsDir)) {
    for (const entry of readdirSync(jobsDir, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const jobPath = `backend/jobs/${entry.name}/job.json`;
      const sourcePath = `backend/jobs/${entry.name}/source/body.stl`;
      if (!existsSync(jobPath) || !existsSync(sourcePath)) continue;
      try {
        const meta = JSON.parse(readFileSync(jobPath, 'utf8'));
        const filename = String(meta.source?.filename || '').toLowerCase();
        if (meta.status === 'completed' && filename.includes('benchy')) {
          candidates.unshift(sourcePath);
        }
      } catch {
        continue;
      }
    }
  }
  for (const candidate of candidates) {
    if (existsSync(candidate)) {
      return { path: candidate, source: 'auto-discovery' };
    }
  }
  return null;
}

const discovered = discoverSolvedStl();
const stlPath = discovered?.path || '';
if (!stlPath) {
  console.error('FAIL: no solved 3DBenchy STL found.');
  console.error('Searched: FOIL_BENCHY_STL, tests/fixtures/3dbenchy.stl, backend/jobs/*/source/body.stl, /tmp/foil-backend-host-exh/fixtures/3dbenchy.stl');
  console.error('Run a solved 3DBenchy STL job, or pass FOIL_BENCHY_STL=/path/to/3dbenchy.stl.');
  process.exit(2);
}

function log(kind, message) {
  const elapsed = ((Date.now() - started) / 1000).toFixed(2);
  console.log(`[${kind}] ${elapsed}s ${message}`);
}

if (!existsSync(stlPath)) {
  console.error(`FAIL: STL not found: ${stlPath}`);
  console.error('Set FOIL_BENCHY_STL to a solved STL (for example the 3dbenchy.stl fixture).');
  process.exit(2);
}
const stlStat = await stat(stlPath);
log('EVENT', `base=${base} stl=${stlPath} (${discovered.source}) bytes=${stlStat.size}`);

const chromePath = process.env.FOIL_CHROME_PATH || process.env.PLAYWRIGHT_CHROME_PATH || '';
const browser = await chromium.launch({
  headless: true,
  ...(chromePath ? { executablePath: chromePath } : {}),
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.setDefaultTimeout(timeoutMs);

const api = [];
page.on('response', (res) => {
  const url = res.url();
  if (!url.includes('/api/flow-match') && !(url.includes('/api/jobs/') && url.includes('/streamlines.json'))) return;
  const entry = { url, status: res.status(), contentType: res.headers()['content-type'] || '' };
  api.push(entry);
  log('API', `${entry.status} ${url.replace(base, '')}`);
});

let failed = false;
try {
  log('STEP', `goto ${base}/`);
  await page.goto(base + '/', { waitUntil: 'load' });

  const badge = page.locator('.backend-badge .solver-label');
  await badge.waitFor({ state: 'visible' });
  let badgeLabel = (await badge.innerText()).trim();
  const badgeDeadline = Date.now() + 15_000;
  while (/Checking local solver/i.test(badgeLabel) && Date.now() < badgeDeadline) {
    await page.waitForTimeout(250);
    badgeLabel = (await badge.innerText()).trim();
  }
  log('STATE', `backend badge: ${badgeLabel}`);
  if (!/Live solver/.test(badgeLabel)) {
    throw new Error(`backend is not live: ${badgeLabel}`);
  }

  log('STEP', 'open sidebar and upload solved STL');
  await page.locator('.nav-burger').first().click();
  const sidebar = page.locator('.app-sidebar');
  await sidebar.waitFor({ state: 'visible' });
  const matchPromise = page.waitForResponse(
    (res) => res.url().includes('/api/flow-match?sha256=') && res.status() === 200,
    { timeout: timeoutMs },
  );
  const streamlinesPromise = page.waitForResponse(
    (res) => res.url().includes('/api/jobs/') && res.url().includes('/streamlines.json') && res.status() === 200,
    { timeout: timeoutMs },
  );
  // Backend job sources on disk are named body.stl; upload under the solved
  // job's display filename so the sidebar status/transcript match the job.
  await sidebar.locator('input[type=file]').setInputFiles({
    name: '3dbenchy.stl',
    mimeType: 'model/stl',
    buffer: readFileSync(stlPath),
  });

  await sidebar.locator('.upload-status').filter({ hasText: '3dbenchy.stl' }).waitFor({
    state: 'visible',
    timeout: timeoutMs,
  });
  log('STATE', 'upload status shows 3dbenchy.stl');

  const note = sidebar.locator('.flow-source-note');
  await note.filter({ hasText: /Per-model solved OpenFOAM streamlines from job /i }).waitFor({
    state: 'visible',
    timeout: timeoutMs,
  });
  const noteText = (await note.innerText()).trim();
  log('STATE', `flow-source-note: ${noteText}`);

  const matchBody = await matchPromise.then((res) => res.json());
  log('STATE', `flow-match matched=${matchBody.matched} job=${matchBody.job_id}`);
  if (matchBody.matched !== true || !matchBody.job_id || !matchBody.streamlines_url) {
    throw new Error(`flow-match did not match a solved job: ${JSON.stringify(matchBody)}`);
  }
  if (!noteText.includes(matchBody.job_id)) {
    throw new Error(`note does not contain matched job id ${matchBody.job_id}: ${noteText}`);
  }

  const streamlines = await streamlinesPromise;
  if (!streamlines.url().includes(matchBody.streamlines_url)) {
    throw new Error(`streamlines request did not use ${matchBody.streamlines_url}: ${streamlines.url()}`);
  }
  log('STATE', `streamlines status=${streamlines.status()} bytes=${(await streamlines.body()).byteLength}`);

  // A solved STL must not show the STEP/OpenCASCADE preview transcript line.
  const transcriptAfterUpload = await sidebar.locator('.upload-what').innerText().catch(() => '');
  if (!/STL\/OBJ preview parses locally/.test(transcriptAfterUpload) || /STEP preview uses local OpenCASCADE/.test(transcriptAfterUpload)) {
    throw new Error(`STL transcript wording is wrong: ${JSON.stringify(transcriptAfterUpload)}`);
  }

  const toggle = sidebar.locator('.toggle-label');
  await toggle.first().waitFor({ state: 'visible' });
  let toggleText = (await toggle.first().innerText()).trim();
  if (!/solved streamlines/i.test(toggleText)) {
    log('STEP', `flow toggle is off (${toggleText}); enabling it`);
    await sidebar.locator('.toggle-row input[type=checkbox]').first().check();
    await page.waitForTimeout(300);
    toggleText = (await toggle.first().innerText()).trim();
  }
  log('STATE', `toggle: ${toggleText}`);
  const shortJob = matchBody.job_id.slice(0, 8);
  if (!toggleText.includes(shortJob)) {
    throw new Error(`toggle does not show solved job ${shortJob}: ${toggleText}`);
  }

  const whatText = await sidebar.locator('.upload-what').innerText().catch(() => '');
  const whatMatched = new RegExp(`matched solved geometry-gci job ${shortJob}`, 'i').test(whatText);
  const transcriptStlOk = /STL\/OBJ preview parses locally/.test(whatText) && !/STEP preview uses local OpenCASCADE/.test(whatText);
  log('STATE', `transcript matched line present: ${whatMatched}; STL wording ok: ${transcriptStlOk}`);
  if (!whatMatched) throw new Error('transcript missing matched solved geometry-gci line');
  if (!transcriptStlOk) throw new Error('STL upload transcript incorrectly claims STEP/OpenCASCADE preview');

  await page.screenshot({ path: screenshotPath });
  const summary = {
    ok: true,
    timestamp_utc: new Date().toISOString(),
    base,
    stl_path: stlPath,
    stl_source: discovered.source,
    stl_bytes: stlStat.size,
    badge: badgeLabel,
    job_id: matchBody.job_id,
    note: noteText,
    toggle: toggleText,
    transcript_matched: whatMatched,
    transcript_stl_ok: transcriptStlOk,
    api: api.filter((entry) => entry.status === 200),
    screenshot: screenshotPath,
  };
  console.log(JSON.stringify(summary, null, 2));
} catch (error) {
  failed = true;
  const diagnostics = {
    ok: false,
    error: String(error?.message || error),
    url: page.url(),
    api,
    badge: await page.locator('.backend-badge .solver-label').innerText().catch(() => ''),
    toggle_labels: await page.locator('.app-sidebar .toggle-label').allInnerTexts().catch(() => []),
    flow_note: await page.locator('.flow-source-note').innerText().catch(() => ''),
    upload_status: await page.locator('.app-sidebar .upload-status').innerText().catch(() => ''),
    screenshot: screenshotPath,
  };
  await page.screenshot({ path: screenshotPath }).catch(() => {});
  console.error(JSON.stringify(diagnostics, null, 2));
} finally {
  await browser.close();
}
if (failed) process.exit(1);
log('DONE', 'real per-model upload verified');
