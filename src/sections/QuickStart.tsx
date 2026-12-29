import { CopyButton } from '../components/CopyButton';

const START_COMMAND = 'bash scripts/start-local.sh --open';

export function QuickStart() {
  return (
    <section id="quickstart" className="quickstart-section" aria-labelledby="quickstart-title">
      <header className="quickstart-header">
        <h2 id="quickstart-title" className="quickstart-title">Start here: one command, three browser actions</h2>
        <p className="quickstart-intro">
          The launcher checks or starts the OpenFOAM backend, builds the app on the same origin, serves it at
          <code>http://127.0.0.1:4174/foil-cfd-site/</code>, and streams labeled <code>EVENT</code>,{' '}
          <code>ERROR</code>, <code>SYSTEM</code>, and <code>APP</code> messages. Nothing is hidden: every line is
          also written to <code>logs/local-stack-&lt;utc&gt;-&lt;pid&gt;.jsonl</code>.
        </p>
      </header>

      <div className="quickstart-command">
        <code>{START_COMMAND}</code>
        <CopyButton text={START_COMMAND} label="Copy command" copiedLabel="Copied command" />
      </div>

      <ol className="quickstart-steps">
        <li>
          <strong>Run the command.</strong> It starts the backend only if needed, builds same-origin, serves the app,
          opens the browser, and prints the local URL and log path. For a headless check use{' '}
          <code>bash scripts/start-local.sh --check</code>.
        </li>
        <li>
          <strong>Open Solver &amp; report → Arbitrary STL/OBJ 3D GCI.</strong> The side panel is under the ☰ menu
          if it is closed.
        </li>
        <li>
          <strong>Upload a closed STL or OBJ and press Run STL/OBJ 3D GCI.</strong> Blank reference values stay
          valid and are labeled <code>derived_from_bounds</code>; progress, gates, and the result table stay on the
          same panel.
        </li>
      </ol>

      <details className="quickstart-diagnostics">
        <summary>Where every message appears (EVENT / ERROR / SYSTEM / APP)</summary>
        <ul>
          <li>
            <strong>Launcher.</strong> <code>EVENT</code> lifecycle, <code>ERROR</code> failures with remediation,{' '}
            <code>SYSTEM</code> host/backend snapshots plus a heartbeat, and <code>APP</code> build/Docker/server
            lines, mirrored to <code>logs/local-stack-&lt;utc&gt;-&lt;pid&gt;.jsonl</code>.
          </li>
          <li>
            <strong>Browser job.</strong> The Hydro panel shows progress and the final result;{' '}
            <code>bash scripts/watch-job.sh &lt;job-id&gt;</code> adds status, progress, system, event, and
            application lines from <code>backend/jobs/&lt;job-id&gt;/</code> (<code>--once</code> for a snapshot).
          </li>
          <li>
            <strong>Evidence run.</strong> <code>bash scripts/record-benchy-e2e.sh</code> prints backend health,
            preview readiness, Playwright/Chrome output and ffmpeg completion, auto-starts its preview if needed,
            and always cleans it up.
          </li>
          <li>
            <strong>Finite-wing GCI.</strong> <code>bash scripts/watch-finite-wing-gci.sh</code> prints verbatim{' '}
            <code>EVENT</code> / <code>ERROR</code> / <code>SYSTEM</code> / <code>APP</code> records;{' '}
            <code>bash scripts/verify-finite-wing-gci.sh</code> validates hashes and counts.
          </li>
        </ul>
      </details>

      <p className="quickstart-links">
        <a href="#guide">Full tool guide →</a>
        <span aria-hidden="true">·</span>
        <a href="#media">Demos &amp; 3D files →</a>
        <span aria-hidden="true">·</span>
        <a href="#readme">Synced README (README.md) →</a>
      </p>
    </section>
  );
}
