import {
  SOLVER_CASE_FACT,
  assumptionsLedger,
  buildOperatingEnvelope,
  buildReportHtml,
  buildReportManifest,
  caseCompatibility,
  deduceIntent,
  downloadBlob,
  slugify,
  studyVerdict,
  type SolverRunSummary,
  type StudyBrief,
} from '../lib/study';

interface Props {
  brief: StudyBrief;
  fromUrl: boolean;
  dismissed: boolean;
  onDismiss: () => void;
  solverRun: SolverRunSummary | null;
}

const VERDICT_STYLE = {
  pass: { bg: 'rgba(16,185,129,0.14)', border: '#059669', fg: '#6EE7B7' },
  caution: { bg: 'rgba(250,204,21,0.14)', border: '#CA8A04', fg: '#FDE047' },
  fail: { bg: 'rgba(249,115,22,0.16)', border: '#EA580C', fg: '#FDBA74' },
};

export function StudyDeliverable({ brief, fromUrl, dismissed, onDismiss, solverRun }: Props) {
  const envelope = buildOperatingEnvelope(brief);
  const compatibility = caseCompatibility(brief);
  const verdict = studyVerdict(brief, envelope, compatibility);
  const intent = deduceIntent(brief);
  const badge = VERDICT_STYLE[verdict.level];
  const base = `foil-${slugify(brief.label)}`;

  return (
    <div className="cfd-study-deliverable">
      {fromUrl && !dismissed && (
        <div className="cfd-study-banner" role="status">
          <div className="cfd-study-banner-head">
            <strong>Study inputs received: {brief.label}</strong>
            <button type="button" onClick={onDismiss} aria-label="Dismiss study banner">×</button>
          </div>
          <p>
            Your study: {brief.spanMeters.toFixed(2)} m span × {brief.chordMeters.toFixed(2)} m chord,
            {brief.aoaDeg.toFixed(1)}° alpha, {brief.speedKnotsMin}–{brief.speedKnotsMax} kt,
            {brief.depthMeters.toFixed(2)} m depth. Live solve generates a parametric NACA 0012 case from these inputs.
            The verified reference case is {SOLVER_CASE_FACT.spanM} m × {SOLVER_CASE_FACT.chordM} m, {SOLVER_CASE_FACT.aoaDeg}°,
            {(SOLVER_CASE_FACT.speedMs / 0.514444).toFixed(1)} kt; its coefficients do not transfer automatically.
          </p>
          <ul>
            {compatibility.deltas.map((d) => (
              <li key={d.name}>
                {d.name}: study {d.study.toFixed(2)} {d.unit} vs solver {d.solver.toFixed(2)} {d.unit}
                {d.within ? ' (within verified envelope)' : ' (outside verified envelope)'}
              </li>
            ))}
          </ul>
          <a href="./hydro.html">Back to Hydro study</a>
        </div>
      )}
      <details className="cfd-study-report">
        <summary>Deliverable: {brief.label} report and manifest</summary>
        <p>
          <span className="cfd-study-badge" style={{ background: badge.bg, borderColor: badge.border, color: badge.fg }}>
            {verdict.level.toUpperCase()} · screening
          </span>{' '}
          {verdict.text}
        </p>
        <p className="cfd-study-intent">
          <strong>Deduced intent:</strong> {intent.decisionLabel} · {intent.deliverableLabel} — {intent.summary}{' '}
          {intent.recommendation}
        </p>
        {solverRun && (
          <p className="cfd-study-run">
            Attached solver job <code>{solverRun.jobId}</code> ({solverRun.caseId}, {solverRun.status}):
            Cd {solverRun.cd?.toFixed(5) ?? '—'}, Cl {solverRun.cl?.toFixed(5) ?? '—'},
            reference area {solverRun.referenceAreaM2?.toFixed(2) ?? '—'} m².
          </p>
        )}
        <ul className="cfd-study-assumptions">
          {assumptionsLedger(brief).slice(0, 3).map((a) => (
            <li key={a.topic}><strong>{a.topic}:</strong> {a.value}</li>
          ))}
        </ul>
        <div className="cfd-study-actions">
          <button type="button" onClick={() => downloadBlob(buildReportHtml(brief, envelope, solverRun), `${base}-screening-report.html`, 'text/html')}>
            Download report (HTML)
          </button>
          <button type="button" onClick={() => downloadBlob(JSON.stringify(buildReportManifest(brief, envelope, solverRun), null, 2) + '\n', `${base}-manifest.json`, 'application/json')}>
            Download manifest (JSON)
          </button>
        </div>
      </details>
    </div>
  );
}
