import { test, expect } from '@playwright/test';

const BASE = (process.env.PLAYWRIGHT_BASE_URL || 'https://swipswaps.github.io/foil-cfd-site').replace(/\/$/, '');
const JOB = 'telemetry-proof';

const health = {
  status: 'online',
  backend: 'OpenFOAM/PyVista',
  solver_available: true,
  blockMesh_available: true,
  snappyHexMesh_available: true,
  checkMesh_available: true,
  vtk_data_available: true,
};

const cases = { cases: [{ case_id: 'building', label: 'External bluff body (building screening)', kind: 'building', external_aero: true, verified: true }] };

// Shape matches GET /api/jobs/<id> from the new backend.
const job = {
  job_id: JOB,
  status: 'running',
  case_id: 'building',
  started_at: Math.floor(Date.now() / 1000) - 172,
  tool: 'simpleFoam',
  progress: {
    time: 214,
    cd: 0.979,
    cl: 0.002,
    force_rows: 214,
    log_bytes: 447494,
    log_age_s: 0,
    residuals: {
      Ux: { initial: 4.6e-5, final: 3.9e-6, iterations: 1 },
      Uy: { initial: 1.7e-4, final: 1.7e-5, iterations: 1 },
      p: { initial: 2.8e-4, final: 1.5e-5, iterations: 2 },
    },
    continuity: { local: 2.3e-7, global: 1.7e-8, cumulative: 1.7e-7 },
    execution_time: 628.59,
    application: [
      'Time = 214',
      'smoothSolver:  Solving for Ux, Initial residual = 4.6e-05, Final residual = 3.9e-06, No Iterations 1',
      'time step continuity errors : sum local = 2.3e-07, global = 1.7e-08, cumulative = 1.7e-07',
      'ExecutionTime = 628.59 s  ClockTime = 643 s',
    ],
  },
  system: {
    elapsed_s: 758,
    timeout_s: 1500,
    timeout_remaining_s: 742,
    log_age_s: 0,
    load1: 8.76,
    mem_available_kb: 8805168,
    mem_total_kb: 15559508,
    disk_free_gb: 623.1,
    pid: 1234,
    proc_state: 'R',
    proc_rss_kb: 51234,
    proc_cpu_s: 700,
  },
  stalled: true,
  stall_seconds: 6,
  events: [
    { at: '2026-12-06T15:31:02Z', kind: 'status', level: 'info', message: 'solve started for building' },
    { at: '2026-12-06T15:31:16Z', kind: 'event', level: 'info', phase: 'snappyHexMesh', message: 'snappyHexMesh started' },
    { at: '2026-12-06T15:32:06Z', kind: 'system', level: 'info', message: 'elapsed 758s · timeout 742s left · load 8.76' },
    {
      at: '2026-12-06T15:41:00Z',
      kind: 'stall',
      level: 'error',
      event: 'simpleFoam phase running but the live log is not growing',
      error: 'simpleFoam idle 6s with no new log bytes (threshold 5s)',
      message: 'simpleFoam idle 6s',
      idle_s: 6,
      application: [
        'time step continuity errors : sum local = 2.3e-07, global = 1.7e-08, cumulative = 1.7e-07',
        'bounding epsilon, min: -1.3 max: 156.2 average: 3.04',
      ],
      log_tail: 'Time = 214\nsmoothSolver:  Solving for Ux, Initial residual = 4.6e-05\n',
    },
    { at: '2026-12-06T15:43:00Z', kind: 'completed', level: 'ok', message: 'solve completed' },
  ],
  log_tail: 'Time = 214\nsmoothSolver:  Solving for Ux, Initial residual = 4.6e-05\n',
};

test.describe('telemetry: app surfaces all five message classes', () => {
  test('status, progress, event, system, and application are visible', async ({ page }) => {
    await page.route('**/api/health', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(health) }),
    );
    await page.route('**/api/cases', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(cases) }),
    );
    await page.route(`**/api/jobs/${JOB}`, (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(job) }),
    );

    await page.goto(`${BASE}/?job=${JOB}`, { waitUntil: 'load' });

    if (!(await page.locator('#cfd').count())) {
      const tab = page.getByRole('tab', { name: /3D Lab/i }).first();
      if (await tab.count()) await tab.click();
    }
    await expect(page.locator('#cfd')).toBeVisible({ timeout: 15_000 });

    const burger = page.getByRole('button', { name: /open sidebar/i }).first();
    if (await burger.count()) await burger.click();
    await expect(page.locator('.app-sidebar').first()).toHaveClass(/open/, { timeout: 5_000 });

    await expect(page.getByText(/External bluff body/).first()).toBeVisible();
    await expect(page.getByText(/Solving · [1-9][0-9]*s/).first()).toBeVisible();

    // status
    await expect(page.locator('.cfd-status-running').first()).toBeVisible();
    await expect(page.getByText(/solve started for building/)).toBeVisible();

    // progress
    await expect(page.getByText(/simpleFoam · Time 214/)).toBeVisible();
    await expect(page.getByText(/Cd 0\.979/)).toBeVisible();
    await expect(page.getByText(/Ux 4\.6e-5/)).toBeVisible();
    await expect(page.getByText(/continuity 1\.7e-7/)).toBeVisible();
    await expect(page.getByText(/exec 629s/)).toBeVisible();

    // system
    await expect(page.getByText(/elapsed 758s/).first()).toBeVisible();
    await expect(page.getByText(/load 8\.76/).first()).toBeVisible();

    // event/system/stall messages (open by default while stalled)
    await expect(page.getByText('Job messages')).toBeVisible();
    await expect(page.getByText(/simpleFoam phase running/).first()).toBeVisible();
    await expect(page.getByText(/no new log bytes/).first()).toBeVisible();
    await expect(page.getByText(/simpleFoam idle 6s/).first()).toBeVisible();
    await expect(page.getByText(/solve completed/)).toBeVisible();

    // application in the stall block (open by default)
    await expect(page.getByText(/Stalled 6s in simpleFoam/)).toBeVisible();
    await expect(page.getByText(/bounding epsilon/).first()).toBeVisible();

    // application via Solver output, opened and visible
    await page.getByText('Solver output', { exact: true }).click();
    await expect(page.getByText(/Time = 214/).first()).toBeVisible();
    await expect(page.getByText(/ExecutionTime = 628\.59/).first()).toBeVisible();

    // Bring the telemetry into the viewport and capture it, not the sidebar top.
    await page.getByText(/Stalled 6s in simpleFoam/).scrollIntoViewIfNeeded();
    await page.screenshot({ path: 'docs/evidence/telemetry-app.png' });
    await page.locator('.app-sidebar').first().screenshot({ path: 'docs/evidence/telemetry-sidebar.png' });
  });
});
