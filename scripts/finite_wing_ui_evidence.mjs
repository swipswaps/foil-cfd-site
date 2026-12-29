#!/usr/bin/env node
/**
 * Record the finite-span 3D structured GCI UI walkthrough.
 *
 * Uses Playwright's built-in video recorder (WebM) and screenshots; converts
 * to VLC-compatible H.264/MP4 with ffmpeg. If the built-in WebM is missing or
 * conversion fails, it falls back to encoding the screenshots captured during
 * the run into an MP4, and records the fallback in the evaluation metadata.
 */
import { createRequire } from 'module';
import { spawnSync } from 'child_process';
import fs from 'fs';
import path from 'path';

const require = createRequire(import.meta.url);
const { chromium } = require('@playwright/test');

const BASE = (process.env.UI_BASE_URL || 'http://127.0.0.1:4399/foil-cfd-site').replace(/\/$/, '');
const ITERATIONS = Number(process.env.UI_ITERATIONS || '30');
const VIDEO_DIR = process.env.UI_VIDEO_DIR || '/tmp/opencode/finite-wing-ui-video';
const SHOT_DIR = process.env.UI_SCREENSHOT_DIR || path.resolve('docs/evidence/screenshots');
const MP4_PATH = process.env.UI_MP4_PATH || path.join(SHOT_DIR, 'gci-finite-wing-ui.mp4');
const META_PATH = process.env.UI_META_PATH || path.join(SHOT_DIR, 'gci-finite-wing-ui-evaluation.json');
const CHROME_PATH = process.env.PLAYWRIGHT_CHROME_PATH || '';
const REQUIRE_COMPLETE = process.env.UI_REQUIRE_COMPLETE === '1';
const HEADLESS = process.env.UI_HEADLESS !== '0';
const BENIGN = /favicon|manifest|ResizeObserver|net::ERR|ERR_BLOCKED|loopback address space|blocked by CORS policy|Failed to load resource|Failed to fetch|WebGL/i;

fs.mkdirSync(SHOT_DIR, { recursive: true });
fs.mkdirSync(VIDEO_DIR, { recursive: true });
const FRAME_DIR = path.join(VIDEO_DIR, 'frames');
fs.mkdirSync(FRAME_DIR, { recursive: true });

const startedUtc = new Date().toISOString();
const started = Date.now();
const events = [];
const errors = [];
let eventSeq = 0;
let errorSeq = 0;
let frameSeq = 0;
const frames = [];

function utc() { return new Date().toISOString(); }
function rel(file) {
  if (!file) return null;
  return path.isAbsolute(file) && file.startsWith(process.cwd() + path.sep)
    ? path.relative(process.cwd(), file)
    : file;
}

function event(kind, phase, message, details = {}, status = 'ok', severity = 'info') {
  const row = {
    schema_version: 'foil-cfd.ui.event.v1',
    timestamp_utc: utc(),
    event_id: `uevt-${String(++eventSeq).padStart(5, '0')}`,
    kind, phase, status, severity, message, details,
  };
  events.push(row);
  return row;
}

function error(category, code, message, remediation, phase, details = {}, fatal = false, severity = 'error') {
  const row = {
    schema_version: 'foil-cfd.ui.error.v1',
    timestamp_utc: utc(),
    error_id: `uerr-${String(++errorSeq).padStart(5, '0')}`,
    severity, category, code, message, remediation, fatal, details,
  };
  errors.push(row);
  event('error', phase, message, { error_id: row.error_id, code, category, fatal, remediation, ...details }, 'failed', severity);
  return row;
}

function ffmpeg(args) {
  const result = spawnSync('ffmpeg', ['-loglevel', 'error', '-y', ...args], { encoding: 'utf8' });
  return {
    ok: result.status === 0,
    status: result.status,
    stderr: (result.stderr || '').trim(),
    stdout: (result.stdout || '').trim(),
  };
}

function ffprobe(file) {
  const result = spawnSync('ffprobe', [
    '-v', 'error', '-show_entries', 'format=duration,size:stream=codec_name,width,height',
    '-of', 'json', file,
  ], { encoding: 'utf8' });
  if (result.status !== 0) {
    return { ok: false, error: (result.stderr || '').trim() };
  }
  try {
    const parsed = JSON.parse(result.stdout || '{}');
    const stream = (parsed.streams || [])[0] || {};
    const format = parsed.format || {};
    return {
      ok: true,
      codec: stream.codec_name || null,
      width: stream.width || null,
      height: stream.height || null,
      duration_s: format.duration ? Number(format.duration) : null,
      size_bytes: format.size ? Number(format.size) : fs.statSync(file).size,
    };
  } catch (err) {
    return { ok: false, error: String(err) };
  }
}

let page;
let context;
let browser;
let videoHandle;
let fatal = null;
let resultPayload = null;
let videoSource = 'playwright-webm';
let videoVerification = null;
let webmPath = null;

async function shot(name, { element = null, frame = false } = {}) {
  const out = path.join(SHOT_DIR, name);
  if (element) await element.screenshot({ path: out });
  else await page.screenshot({ path: out });
  event('screenshot', 'evidence', `captured ${name}`, { path: rel(out) });
  if (frame) {
    frameSeq += 1;
    const framePath = path.join(FRAME_DIR, `frame-${String(frameSeq).padStart(4, '0')}.png`);
    fs.copyFileSync(out, framePath);
    frames.push(framePath);
  }
  return out;
}

try {
  if (!fs.existsSync(path.join(process.cwd(), 'dist', 'hydro.html'))) {
    throw new Error('dist/hydro.html missing; run npm run build before recording');
  }
  event('run_start', 'init', 'starting finite-wing UI evidence capture', {
    base_url: BASE, iterations_override: ITERATIONS, headless: HEADLESS,
    chrome_path: CHROME_PATH || '(playwright bundled chromium)',
    screenshot_dir: rel(SHOT_DIR), mp4_path: rel(MP4_PATH),
  });

  browser = await chromium.launch({
    headless: HEADLESS,
    executablePath: CHROME_PATH || undefined,
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--no-first-run'],
  });
  context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    ignoreHTTPSErrors: true,
    recordVideo: { dir: VIDEO_DIR, size: { width: 1440, height: 900 } },
  });
  page = await context.newPage();
  page.setDefaultTimeout(45_000);

  page.on('console', (message) => {
    if (message.type() !== 'error') return;
    const text = message.text();
    event('console_error', 'browser', text, { url: page.url() }, 'warning', 'warning');
    if (!BENIGN.test(text)) {
      error('browser_console', 'CONSOLE_ERROR', text, 'Inspect the browser console and page state.',
        'browser', { url: page.url() }, false, 'warning');
    }
  });
  page.on('pageerror', (err) => {
    error('browser_runtime', 'PAGE_ERROR', err.message, 'Inspect the page error and rebuild dist.',
      'browser', { url: page.url() }, false, 'error');
  });

  // Optionally shorten the live API run for a practical evidence capture while
  // still going through the real browser -> same-origin proxy -> OpenFOAM API.
  await page.route('**/api/hydrofoil/gci', async (route) => {
    const req = route.request();
    if (req.method() !== 'POST') return route.continue();
    let body = {};
    try { body = JSON.parse(req.postData() || '{}'); } catch { return route.continue(); }
    if (body.mode === 'structuredX3d' && ITERATIONS !== body.iterations) {
      const originalIterations = body.iterations;
      body.iterations = ITERATIONS;
      event('api_route_override', 'request', `rewrote structuredX3d iterations to ${ITERATIONS}`, {
        original_iterations: originalIterations, requested_iterations: ITERATIONS,
      });
      const headers = { ...req.headers(), 'content-type': 'application/json' };
      delete headers['content-length'];
      try {
        const response = await route.fetch({
          postData: JSON.stringify(body),
          headers,
          timeout: Number(process.env.UI_TIMEOUT_MS || '1200000'),
        });
        await route.fulfill({ response });
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        error('api_route', 'ROUTE_FETCH_FAILED', message,
          'Check the backend API, timeout, and whether a finite-wing solve is already running.',
          'request', { iterations: ITERATIONS }, true, 'error');
        try { await route.fulfill({ status: 502, contentType: 'application/json', body: JSON.stringify({ detail: message }) }); } catch (fulfillErr) {
          event('api_route_fulfill_error', 'request', String(fulfillErr), {}, 'warning', 'warning');
        }
      }
      return;
    }
    return route.continue();
  });

  await page.goto(`${BASE}/hydro.html`, { waitUntil: 'load' });
  await page.locator('.hydro-workbench').waitFor();
  await page.waitForFunction(
    () => /Live solver|Backend online|Static demo|Backend offline|Static mode/.test(document.body.innerText),
    null,
    { timeout: 20_000 },
  );
  if (!(await page.getByText(/Live solver|Backend online/).count())) {
    throw new Error('backend is not online; start the local OpenFOAM backend and serve-local proxy');
  }
  const workbench = page.locator('.hydro-workbench');
  await workbench.getByRole('button', { name: 'Solver & report', exact: true }).click();
  const panel = page.locator('.hydro-gci-panel');
  await panel.waitFor();
  await panel.scrollIntoViewIfNeeded();
  await shot('gci-finite-wing-ui-panel.png', { frame: true });

  const runButton = panel.getByRole('button', { name: /Run finite.?span 3D GCI/i });
  await runButton.waitFor();
  await runButton.click();
  event('run_click', 'ui', 'clicked Run finite-span 3D GCI', { button: await runButton.innerText() });
  await page.waitForTimeout(800);
  await shot('gci-finite-wing-ui-running.png', { frame: true });

  // Poll for completion while taking occasional frames for the fallback video.
  const deadline = Date.now() + Number(process.env.UI_TIMEOUT_MS || '1200000');
  let done = false;
  while (Date.now() < deadline) {
    const statusText = await panel.innerText();
    if (/GCI COMPLETE|GCI INCONCLUSIVE|FAILED/i.test(statusText)) { done = true; break; }
    const alert = panel.locator('[role="alert"]');
    if (await alert.count()) {
      const alertText = await alert.first().innerText();
      if (alertText.trim()) throw new Error(`UI GCI error: ${alertText.trim()}`);
    }
    await page.waitForTimeout(1500);
    if (frameSeq < 80) {
      frameSeq += 1;
      const progressFrame = path.join(FRAME_DIR, `frame-${String(frameSeq).padStart(4, '0')}.png`);
      await page.screenshot({ path: progressFrame });
      frames.push(progressFrame);
    }
  }
  if (!done) throw new Error('timed out waiting for finite-wing GCI result');
  const finalText = await panel.innerText();
  if (/FAILED/i.test(finalText)) throw new Error(`UI GCI failed: ${finalText.slice(0, 400)}`);
  await panel.scrollIntoViewIfNeeded();
  await shot('gci-finite-wing-ui-result.png', { frame: true });
  await shot('gci-finite-wing-ui-panel-detail.png', { element: panel });
  await shot('gci-finite-wing-real-ui.png', { frame: true });

  if (REQUIRE_COMPLETE && !/GCI COMPLETE/i.test(finalText)) {
    throw new Error('UI run is INCONCLUSIVE; UI_REQUIRE_COMPLETE=1 requires GCI COMPLETE');
  }
  const levelRows = await panel.locator('tbody tr').allInnerTexts();
  const rawResult = await page.evaluate(() => {
    try { return window.localStorage.getItem('foil.gciResult'); } catch { return null; }
  });
  try { resultPayload = rawResult ? JSON.parse(rawResult) : null; } catch { resultPayload = null; }
  if (!resultPayload) {
    error('ui_result', 'RESULT_JSON_MISSING', 'foil.gciResult was not stored in localStorage',
      'Inspect the API response and HydroLab runGci.', 'ui', {}, false, 'warning');
  } else {
    event('result_received', 'ui', `result status=${resultPayload.status} mode=${resultPayload.mesh_mode}`, {
      status: resultPayload.status,
      mesh_mode: resultPayload.mesh_mode,
      synthetic: resultPayload.synthetic,
      levels: resultPayload.levels?.length,
    });
  }
  event('dom_result', 'ui', 'captured result DOM table rows', { rows: levelRows });
  if (levelRows.length !== 3) {
    error('ui_result', 'LEVEL_ROWS_MISMATCH', `expected 3 level rows, found ${levelRows.length}`,
      'Check the GCI result table rendering.', 'ui', { rows: levelRows }, false, 'warning');
  }
} catch (err) {
  fatal = err instanceof Error ? err.message : String(err);
  error('ui_capture', 'UI_CAPTURE_FAILED', fatal,
    'Inspect the UI state, backend health, and the node stderr/log.', 'ui', {}, true, 'error');
} finally {
  try {
    if (page) {
      videoHandle = page.video();
      await context?.close();
      await browser?.close();
      if (videoHandle) {
        try { webmPath = await videoHandle.path(); } catch (err) {
          event('video_path_error', 'video', String(err), {}, 'warning', 'warning');
        }
      }
    } else {
      await context?.close();
      await browser?.close();
    }
  } catch (err) {
    event('close_error', 'video', String(err), {}, 'warning', 'warning');
  }
}

if (webmPath && fs.existsSync(webmPath) && fs.statSync(webmPath).size > 0) {
  event('video_capture', 'video', 'Playwright built-in WebM captured', {
    path: webmPath, size_bytes: fs.statSync(webmPath).size,
  });
  const converted = ffmpeg([
    '-i', webmPath, '-c:v', 'libopenh264', '-preset', 'medium', '-crf', '23',
    '-pix_fmt', 'yuv420p', '-movflags', '+faststart', MP4_PATH,
  ]);
  if (!converted.ok) {
    error('video_convert', 'FFMPEG_WEBM_FAILED', converted.stderr || `ffmpeg rc=${converted.status}`,
      'Check the WebM and ffmpeg libopenh264; the screenshot pipeline fallback will run.',
      'video', { webm: webmPath, mp4: MP4_PATH }, false, 'warning');
  }
} else {
  event('video_capture_missing', 'video', 'built-in Playwright WebM was not written', {
    path: webmPath,
  }, 'warning', 'warning');
}

if (!fs.existsSync(MP4_PATH) || fs.statSync(MP4_PATH).size === 0) {
  // Pipeline fallback: encode the frames saved during the walkthrough.
  if (frames.length === 0) {
    error('video_fallback', 'NO_FRAMES', 'no WebM and no fallback frames were captured',
      'Check screenshot/frame writes and the recorder.', 'video', {}, true, 'error');
  } else {
    videoSource = 'screenshot-fallback';
    event('video_fallback', 'video', `encoding ${frames.length} screenshot frames to MP4`, {
      frame_dir: FRAME_DIR, frames: frames.length,
    }, 'warning', 'warning');
    const fallback = ffmpeg([
      '-framerate', '1', '-i', path.join(FRAME_DIR, 'frame-%04d.png'),
      '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p',
      '-c:v', 'libopenh264', '-preset', 'medium', '-crf', '23',
      '-movflags', '+faststart', MP4_PATH,
    ]);
    if (!fallback.ok) {
      error('video_fallback', 'FFMPEG_FRAMES_FAILED', fallback.stderr || `ffmpeg rc=${fallback.status}`,
        'Check ffmpeg and the frame sequence.', 'video', { frames: frames.length }, true, 'error');
    }
  }
}

let mp4Ok = false;
const screenshotChecks = [];
if (fs.existsSync(MP4_PATH) && fs.statSync(MP4_PATH).size > 0) {
  videoVerification = ffprobe(MP4_PATH);
  if (!videoVerification.ok) {
    error('video_verify', 'FFPROBE_FAILED', videoVerification.error || 'ffprobe failed',
      'Check ffprobe installation and the encoded MP4.', 'video', { mp4: MP4_PATH }, true, 'error');
  } else {
    mp4Ok = Boolean(videoVerification.duration_s > 0 && videoVerification.width > 0 && videoVerification.height > 0);
    if (!mp4Ok) {
      error('video_verify', 'MP4_INVALID', 'ffprobe returned zero duration or dimensions',
        'Re-encode the video with the built-in or screenshot fallback pipeline.',
        'video', videoVerification, true, 'error');
    }
  }
} else {
  error('video_verify', 'MP4_MISSING', 'final MP4 was not created',
    'Run scripts/record-finite-wing-evidence.sh and inspect its log.', 'video', {}, true, 'error');
}

for (const name of [
  'gci-finite-wing-ui-panel.png', 'gci-finite-wing-ui-running.png',
  'gci-finite-wing-ui-result.png', 'gci-finite-wing-ui-panel-detail.png',
  'gci-finite-wing-real-ui.png',
]) {
  const file = path.join(SHOT_DIR, name);
  const exists = fs.existsSync(file) && fs.statSync(file).size > 0;
  screenshotChecks.push({ name, path: rel(file), exists });
  if (!exists) {
    error('screenshot_verify', 'SCREENSHOT_MISSING', `missing screenshot ${name}`,
      'Inspect the UI capture steps.', 'evidence', { path: rel(file) }, false, 'error');
  }
}

const finishedUtc = utc();
const durationS = Math.round((Date.now() - started) / 100) / 10;
const fatalErrors = errors.filter((e) => e.fatal);
const status = fatal || fatalErrors.length || !mp4Ok ? 'failed' : 'pass';
const metadata = {
  schema_version: 'foil-cfd.ui.evaluation.v1',
  run_id: `fwui-${startedUtc.replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z')}`,
  mode: 'finite-wing-ui-walkthrough',
  started_utc: startedUtc,
  finished_utc: finishedUtc,
  duration_s: durationS,
  status,
  base_url: BASE,
  iterations_outcome: resultPayload?.iterations ?? ITERATIONS,
  iterations_override: ITERATIONS,
  result: resultPayload ? {
    status: resultPayload.status,
    mesh_mode: resultPayload.mesh_mode,
    synthetic: resultPayload.synthetic,
    iterations: resultPayload.iterations,
    method: resultPayload.method,
    levels: (resultPayload.levels || []).map((row) => ({
      level: row.level,
      cells: row.cells,
      cd: row.cd,
      cl: row.cl,
      mesh_ok: row.mesh_ok,
      y_plus: row.y_plus,
      elapsed_s: row.elapsed_s,
    })),
    gci: resultPayload.gci,
    errors: resultPayload.errors || [],
    evaluation: resultPayload.evaluation || null,
  } : null,
  verification: {
    passed: status === 'pass',
    mp4_exists: fs.existsSync(MP4_PATH) && fs.statSync(MP4_PATH).size > 0,
    mp4_path: rel(MP4_PATH),
    mp4_source: videoSource,
    mp4: videoVerification,
    webm_path: webmPath,
    screenshots: screenshotChecks,
    screenshot_frames: frames.length,
    builtin_video_ok: videoSource === 'playwright-webm' && mp4Ok,
    fallback_used: videoSource === 'screenshot-fallback',
  },
  event_count: events.length,
  error_count: errors.length,
  events,
  errors,
  artifacts: {
    mp4: rel(MP4_PATH),
    screenshots: rel(SHOT_DIR),
    evaluation: rel(META_PATH),
    webm: webmPath,
  },
};

fs.mkdirSync(path.dirname(META_PATH), { recursive: true });
fs.writeFileSync(META_PATH, `${JSON.stringify(metadata, null, 2)}\n`);
fs.writeFileSync(path.join(VIDEO_DIR, 'webm-path.txt'), `${webmPath || ''}\n`);

console.log(JSON.stringify({
  status,
  mp4: rel(MP4_PATH),
  mp4_source: videoSource,
  mp4_verification: videoVerification,
  screenshots: screenshotChecks.map((s) => s.path),
  metadata: rel(META_PATH),
  event_count: events.length,
  error_count: errors.length,
  fatal_errors: fatalErrors.map((e) => `${e.code}: ${e.message}`),
  result_status: resultPayload?.status ?? null,
}, null, 2));
process.exit(status === 'pass' ? 0 : 1);
