import { useState } from 'react';
import { DevicePanel, type DevicePick, type DetectedDevice } from './DevicePanel';
import { ModelUploader } from './ModelUploader';
import type { SceneContent } from '../data/scene';
import { fmtProbe, type ProbeSample } from '../lib/probe';
import type { BackendStatus } from '../hooks/useBackendProbe';
import { caseBadge, type CaseInfo } from '../lib/cases';
import type { JobEvent, JobTelemetry } from '../lib/analysis';

function sci(value?: number | null): string {
  return typeof value === 'number' ? value.toExponential(1) : '—';
}

function fmt(value?: number | null, digits = 3): string {
  return typeof value === 'number' ? value.toFixed(digits) : '—';
}

function gb(kb?: number | null): string {
  return typeof kb === 'number' ? `${(kb / 1e6).toFixed(1)} GB` : '—';
}

function latestStall(telemetry: JobTelemetry): JobEvent | undefined {
  return [...(telemetry.events ?? [])].reverse().find((event) => event.kind === 'stall');
}

function stallApplication(telemetry: JobTelemetry): string {
  const lines = latestStall(telemetry)?.application ?? [];
  return lines.length > 0 ? lines.join('\n') : telemetry.log_tail || 'no log output yet';
}

function solverOutput(telemetry: JobTelemetry): string {
  const current = telemetry.progress?.application ?? [];
  if (current.length > 0) return current.join('\n');
  const events = [...(telemetry.events ?? [])].reverse();
  const latest = events.find((event) => event.application && event.application.length > 0);
  return (latest?.application ?? []).join('\n') || telemetry.log_tail || '';
}

interface Props {
  open: boolean;
  onClose: () => void;
  devicePick: DevicePick;
  detectedDevice: DetectedDevice;
  onDeviceChange: (d: DevicePick) => void;
  sceneContent: SceneContent;
  onSceneChange: (c: SceneContent) => void;
  flow: boolean;
  onFlowChange: (v: boolean) => void;
  speed: number;
  onSpeedChange: (s: number) => void;
  rotationX: number;
  rotationY: number;
  rotationZ: number;
  onRotationChange: (axis: 'x' | 'y' | 'z', v: number) => void;
  onRotationReset: () => void;
  cadStatus: 'probing' | 'online' | 'offline';
  cadUrl: string;
  onCadRetry: () => void;
  backendMode: 'static' | 'cfd';
  backendStatus: BackendStatus;
  backendUrl: string;
  solverAvailable: boolean;
  onBackendRetry: () => void;
  cfdCases: CaseInfo[];
  cfdCaseId: string;
  cfdCase: CaseInfo | null;
  onCfdCaseChange: (id: string) => void;
  cfdJobId: string | null;
  cfdJobStatus: string;
  cfdJobStep: string;
  cfdElapsed: number;
  telemetry: JobTelemetry | null;
  cfdConnectionLost: boolean;
  cfdError: string | null;
  onCfdSolve: () => void;
  onCfdCancel: () => void;
  onCfdRetry: () => void;
  onCfdRetryPoll: () => void;
  lastProbe: ProbeSample | null;
  onFocusProbe: () => void;
}

const STEPS = ['Meshing', 'Solving', 'Post-processing'] as const;

export function Sidebar({
  open, onClose,
  devicePick, detectedDevice, onDeviceChange,
  sceneContent, onSceneChange,
  flow, onFlowChange,
  speed, onSpeedChange,
  rotationX, rotationY, rotationZ, onRotationChange, onRotationReset,
  cadStatus, cadUrl, onCadRetry,
  backendUrl, solverAvailable, onBackendRetry,
  cfdCases, cfdCaseId, cfdCase, onCfdCaseChange,
  cfdJobId, cfdJobStatus, cfdJobStep, cfdElapsed, telemetry, cfdConnectionLost, cfdError,
  onCfdSolve, onCfdCancel, onCfdRetry, onCfdRetryPoll,
  lastProbe, onFocusProbe,
}: Props) {
  const [copied, setCopied] = useState(false);
  const solving = cfdJobStatus === 'running' || cfdJobStatus === 'submitting' || cfdJobStatus === 'queued';
  // backendUrl is only set when the probe actually got a 200 from /api/health.
  // Use it as the single source of truth instead of backendMode, which can drift.
  const backendOnline = !!backendUrl;
  const terminal = cfdJobStatus === 'completed' || cfdJobStatus === 'failed' || cfdJobStatus === 'cancelled' || cfdJobStatus === 'stopped';
  const activeStep =
    cfdJobStatus === 'submitting' || cfdJobStatus === 'queued'
      ? 0
      : cfdJobStatus === 'running'
      ? 1
      : cfdJobStatus === 'completed'
      ? STEPS.length
      : -1;
  const externalCase = cfdCase?.external_aero === true;
  const caseLabel = cfdCase?.label ?? 'Bundled solver case';

  const copyJobId = async () => {
    if (!cfdJobId) return;
    try {
      await navigator.clipboard.writeText(cfdJobId);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <aside id="app-sidebar" className={`app-sidebar ${open ? 'open' : ''}`} aria-hidden={!open} inert={!open}>
      <div className="sidebar-head">
        <span className="sidebar-brand">
          FOIL<span>.CFD</span>
        </span>
        <button type="button" className="sidebar-close" onClick={onClose} aria-label="Close sidebar">
          ×
        </button>
      </div>

      <DevicePanel pick={devicePick} detected={detectedDevice} onChange={onDeviceChange} />

      <ModelUploader
        content={sceneContent}
        onChange={onSceneChange}
        flow={flow}
        onFlowChange={onFlowChange}
        backendOrigin={backendUrl}
      />

      <div className="sidebar-section">
        <div className="sidebar-section-label">
          Object rotation
          <button type="button" className="sidebar-reset" onClick={onRotationReset}>Reset</button>
        </div>
        <div className="rot-slider">
          <label htmlFor="rot-pitch">Pitch (Z)</label>
          <input id="rot-pitch" type="range" min={-180} max={180} step={1} value={rotationZ}
            onChange={(e) => onRotationChange('z', Number(e.target.value))} />
          <span>{rotationZ.toFixed(0)}°</span>
        </div>
        <div className="rot-slider">
          <label htmlFor="rot-yaw">Yaw (Y)</label>
          <input id="rot-yaw" type="range" min={-180} max={180} step={1} value={rotationY}
            onChange={(e) => onRotationChange('y', Number(e.target.value))} />
          <span>{rotationY.toFixed(0)}°</span>
        </div>
        <div className="rot-slider">
          <label htmlFor="rot-roll">Roll (X)</label>
          <input id="rot-roll" type="range" min={-180} max={180} step={1} value={rotationX}
            onChange={(e) => onRotationChange('x', Number(e.target.value))} />
          <span>{rotationX.toFixed(0)}°</span>
        </div>
        <div className="speed-row">
          <label htmlFor="flow-speed">Speed</label>
          <input id="flow-speed" type="range" min={0.5} max={5} step={0.1}
            value={speed} onChange={(e) => onSpeedChange(Number(e.target.value))} />
          <span className="speed-value">{speed.toFixed(1)}×</span>
        </div>
        <div className="flow-approx">
          Streamlines and moving particles follow the body. Uploaded STL/OBJ
          models with a matching completed solve use per-model OpenFOAM
          streamlines; 3DBenchy STL has a built-in solved reference, STEP
          previews and unmatched models use potential-flow streamlines around
          the actual bounds. Rotate to change the wind angle; for measured
          field slices, open the 3D Lab.
        </div>
      </div>

      <div className="sidebar-section">
        <div className="sidebar-section-label">
          Scientific tools
          <span className="sidebar-section-hint">{backendOnline ? 'live' : 'static'}</span>
        </div>

        {backendOnline ? (
          <>
            {cfdCases.length > 1 && (
              <label className="cfd-case-picker">
                <span>Solve case</span>
                <select
                  value={cfdCaseId}
                  onChange={(e) => onCfdCaseChange(e.target.value)}
                  aria-label="CFD solve case"
                >
                  {cfdCases.map((option) => (
                    <option key={option.case_id} value={option.case_id}>
                      {option.label}{option.verified ? '' : ' (screening)'}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <button
              type="button"
              onClick={onCfdSolve}
              disabled={solving}
              className="upload-btn upload-btn-full solve-btn"
              title={solverAvailable
                ? (externalCase
                    ? 'Run a live external-aero snappyHexMesh + simpleFoam solve'
                    : 'Run a live simpleFoam solve on the bundled 2D channel case')
                : 'Render a synthetic field preview; no CFD solver is run'}
            >
              {solving
                ? (cfdJobStatus === 'submitting' ? 'Submitting…' : `Solving… ${cfdElapsed}s`)
                : solverAvailable
                ? 'Run live solve'
                : 'Preview field'}
            </button>
            <p className="solve-note">
              {solverAvailable
                ? (externalCase
                    ? `${caseLabel} · snappyHexMesh + simpleFoam · long solve; the screening estimate is instant`
                    : 'Bundled 2D channel case · simpleFoam · about 30 seconds')
                : (externalCase
                    ? `${caseLabel} needs the OpenFOAM solver; connect the full backend`
                    : 'Synthetic field preview · no CFD solver runs')}
            </p>
            {cfdCase && <p className="solve-note solve-note-badge">{caseBadge(cfdCase)}</p>}
            {backendOnline && solverAvailable && externalCase && cfdCase && (
              <div className="cfd-preflight">
                <strong>Preflight</strong> · {cfdCase.reference_area_m2 ? `Aref ${cfdCase.reference_area_m2} m²` : 'reference area in case'}
                {cfdCase.free_stream_speed_ms ? ` · inlet ${cfdCase.free_stream_speed_ms} m/s` : ''}
                {cfdCaseId === 'hydrofoil' ? ' · about 7 minutes' : ''}
                <br />
                Check mesh and residuals after the run. No cavitation, free-surface, or structural model is included.
              </div>
            )}

            {telemetry?.progress && (
              <div className="cfd-telemetry-card">
                <p className="cfd-telemetry-line">
                  {telemetry.tool ? `${telemetry.tool} · ` : ''}
                  Time {telemetry.progress.time ?? '—'} · Cd {fmt(telemetry.progress.cd)} · Cl{' '}
                  {fmt(telemetry.progress.cl)}
                </p>
                <p className="cfd-telemetry-line">
                  {Object.entries(telemetry.progress.residuals ?? {})
                    .slice(0, 4)
                    .map(([field, res]) => `${field} ${sci(res.initial)}`)
                    .join(' · ') || 'no residuals yet'}
                  {typeof telemetry.progress.continuity?.cumulative === 'number'
                    ? ` · continuity ${sci(telemetry.progress.continuity.cumulative)}`
                    : ''}
                  {typeof telemetry.progress.execution_time === 'number'
                    ? ` · exec ${Math.round(telemetry.progress.execution_time)}s`
                    : ''}
                </p>
              </div>
            )}
            {telemetry?.system && (
              <p className="cfd-telemetry-line cfd-system">
                elapsed {telemetry.system.elapsed_s ?? '—'}s · timeout{' '}
                {telemetry.system.timeout_remaining_s ?? '—'}s left · log age{' '}
                {telemetry.system.log_age_s ?? '—'}s · load {telemetry.system.load1 ?? '—'} · mem{' '}
                {gb(telemetry.system.mem_available_kb)}/{gb(telemetry.system.mem_total_kb)} · disk{' '}
                {telemetry.system.disk_free_gb ?? '—'} GB
                {telemetry.system.pid
                  ? ` · pid ${telemetry.system.pid} (${telemetry.system.proc_state ?? '?'})`
                  : ''}
              </p>
            )}
            {telemetry?.stalled && (
              <div className="cfd-stall" role="status">
                <strong>
                  Stalled {telemetry.stall_seconds ?? 0}s in {telemetry.tool || 'solver'}
                </strong>
                {latestStall(telemetry)?.event && (
                  <p className="cfd-telemetry-line">{latestStall(telemetry)?.event}</p>
                )}
                {latestStall(telemetry)?.error && (
                  <p className="cfd-telemetry-line">{latestStall(telemetry)?.error}</p>
                )}
                {telemetry.system && (
                  <p className="cfd-telemetry-line">
                    elapsed {telemetry.system.elapsed_s ?? '—'}s · log age{' '}
                    {telemetry.system.log_age_s ?? '—'}s · timeout{' '}
                    {telemetry.system.timeout_remaining_s ?? '—'}s left
                  </p>
                )}
                <details open>
                  <summary>Application messages</summary>
                  <pre>{stallApplication(telemetry)}</pre>
                </details>
              </div>
            )}
            {telemetry?.events?.some((event) => event.kind !== 'progress') && (
              <details className="cfd-telemetry-events" open={Boolean(telemetry.stalled)}>
                <summary>Job messages</summary>
                <ul>
                  {(telemetry.events ?? [])
                    .filter((event) => event.kind !== 'progress')
                    .slice(-12)
                    .map((event, i) => (
                      <li
                        key={`${event.at}-${i}`}
                        className={`cfd-msg cfd-msg-${event.level ?? 'info'}`}
                      >
                        <span className="cfd-msg-at">{event.at?.slice(11, 19) ?? ''}</span>{' '}
                        <span className="cfd-msg-kind">{event.kind}</span>{' '}
                        <span className="cfd-msg-text">
                          {event.message || event.error || event.event || (event.idle_s ? `idle ${event.idle_s}s` : '')}
                        </span>
                        {event.application && event.application.length > 0 && (
                          <pre className="cfd-msg-app">{event.application.slice(-4).join('\n')}</pre>
                        )}
                      </li>
                    ))}
                </ul>
              </details>
            )}
            {telemetry && (telemetry.log_tail || telemetry.events?.length) && (
              <details className="cfd-telemetry-events">
                <summary>Solver output</summary>
                <pre className="cfd-msg-app">{solverOutput(telemetry)}</pre>
              </details>
            )}
            {cfdJobId && cfdJobStatus !== 'idle' && (
              <div className="cfd-solve-status" aria-live="polite">
                <ol className="cfd-steps">
                  {STEPS.map((label, i) => (
                    <li
                      key={label}
                      className={i === activeStep ? 'active' : i < activeStep ? 'done' : ''}
                      aria-current={i === activeStep ? 'step' : undefined}
                    >
                      {label}
                    </li>
                  ))}
                </ol>
                <div className="cfd-sidebar-status">
                  <span className={`cfd-status-dot cfd-status-${cfdJobStatus}`} />
                  <span>
                    Job <code>{cfdJobId.slice(0, 8)}</code>
                    {cfdJobStep ? ` · ${cfdJobStep}` : ''}
                    {solving ? ` · ${cfdElapsed}s` : ''}
                  </span>
                  <button type="button" className="upload-reset" onClick={copyJobId}>
                    {copied ? 'Copied' : 'Copy ID'}
                  </button>
                </div>
              </div>
            )}

            {solving && (
              <button type="button" className="upload-reset" onClick={onCfdCancel}>
                Stop watching
              </button>
            )}

            {cfdJobStatus === 'stopped' && (
              <div className="upload-error">
                Stopped watching. The solver job may still be running on the host.
                <button type="button" className="upload-reset" onClick={onCfdRetry}>
                  Run a new solve
                </button>
              </div>
            )}

            {cfdConnectionLost && !terminal && (
              <div className="upload-error">
                Connection lost to the local solver. The job may still be running.
                <button type="button" className="upload-reset" onClick={onCfdRetryPoll}>Reconnect</button>
              </div>
            )}

            {cfdError && (
              <div className="upload-error">
                {cfdError}
                {cfdJobId ? ` · job ${cfdJobId.slice(0, 8)}` : ''}
              </div>
            )}

            {(cfdJobStatus === 'failed' || cfdJobStatus === 'cancelled') && (
              <button type="button" className="upload-btn upload-btn-full" onClick={onCfdRetry}>
                Run again
              </button>
            )}
          </>
        ) : (
          <div className="flow-approx">
            Static demo · sample wing. Connect a local solver to run a live solve.
            <button type="button" onClick={onBackendRetry} className="upload-reset">
              Connect local backend
            </button>
            <details className="self-host">
              <summary>Run it locally</summary>
              <p>
                On the host with the solver, run{' '}
                <code>bash scripts/start-local.sh --open</code>. It checks or starts
                the backend, builds same-origin, serves the app, opens the browser,
                and streams EVENT / ERROR / SYSTEM / APP messages to
                logs/local-stack-*.jsonl.
              </p>
              <p>
                Manual alternative:{' '}
                <code>docker compose -f docker-compose.openfoam.yml up -d --build</code>{' '}
                then <code>bash scripts/serve-local.sh --build --port 4174</code>.
              </p>
            </details>
          </div>
        )}

        <a href="#cfd" className="cfd-sidebar-jump" onClick={onClose}>
          Jump to 3D lab ↓
        </a>

        {lastProbe ? (
          <button
            type="button"
            className="cfd-sidebar-probe cfd-sidebar-probe-btn"
            onClick={() => { onFocusProbe(); onClose(); }}
            title="Re-center the 3D camera on this sample"
          >
            <span className="cfd-sidebar-probe-label">Last probe · re-center</span>
            p {fmtProbe(lastProbe.p)} · |U| {fmtProbe(lastProbe.u)} · T {fmtProbe(lastProbe.t)}
          </button>
        ) : (
          <div className="cfd-sidebar-probe" aria-live="polite">
            <span className="cfd-sidebar-probe-muted">No probe yet · use the probe station or click the 3D surface</span>
          </div>
        )}
      </div>

      <div className="sidebar-section">
        <div className="sidebar-section-label">CAD editor</div>
        {cadStatus === 'online' ? (
          <a href={cadUrl} target="_blank" rel="noreferrer" className="cad-link">
            Open SketchForge-3D ↗
            <span className="cad-link-hint">import STL · booleans · export STL/OBJ/STEP</span>
          </a>
        ) : cadStatus === 'probing' ? (
          <span className="cad-status">Checking local editor…</span>
        ) : (
          <div className="cad-offline">
            <span className="cad-status">Optional local CAD editor (SketchForge-3D) not detected.</span>
            <button type="button" className="upload-btn" onClick={onCadRetry}>Retry</button>
            <details className="self-host">
              <summary>Self-host the editor</summary>
              <p>
                Start the editor container with <code>docker compose up -d</code>.
              </p>
            </details>
          </div>
        )}
      </div>

      <nav className="sidebar-nav" aria-label="Sidebar sections">
        <a href="#top" onClick={onClose}>Overview</a>
        <a href="#quickstart" onClick={onClose}>Quick start</a>
        <a href="#cfd" onClick={onClose}>CFD Lab</a>
        <a href="#media" onClick={onClose}>Demos &amp; 3D files</a>
        <a href="#guide" onClick={onClose}>Guide</a>
        <a href="#readme" onClick={onClose}>README</a>
        <a href="#projects" onClick={onClose}>Projects</a>
      </nav>

      <div className="sidebar-foot">
        <a href="https://github.com/swipswaps/foil-cfd-site" target="_blank" rel="noreferrer">
          GitHub ↗
        </a>
      </div>
    </aside>
  );
}
