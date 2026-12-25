export type StudyUseCase = 'e-foil' | 'racing' | 'auv';
export type IntentDecision = 'balanced' | 'speed' | 'efficiency' | 'solver-ready';
export type IntentDeliverable = 'report' | 'solver' | 'both';

export interface StudyBrief {
  useCase: StudyUseCase;
  label: string;
  craftMassKg: number;
  speedKnotsMin: number;
  speedKnotsMax: number;
  depthMeters: number;
  waterTempC: number;
  salinityPsu: number;
  spanMeters: number;
  chordMeters: number;
  aoaDeg: number;
  intentDecision: IntentDecision;
  intentDeliverable: IntentDeliverable;
}

export interface IntentOption<T extends string> {
  id: T;
  label: string;
  detail: string;
}

export const INTENT_DECISIONS: IntentOption<IntentDecision>[] = [
  { id: 'balanced', label: 'Clear lift, drag and cavitation', detail: 'Compare the whole-envelope verdict, cavitation limits and target lift across speeds.' },
  { id: 'speed', label: 'Find the highest cavitation-safe speed', detail: 'Maximize speed subject to no cavitation inception (-Cp,min below sigma).' },
  { id: 'efficiency', label: 'Maximize cruise efficiency (L/D)', detail: 'Find the best non-cavitating lift-to-drag point before spending solver time.' },
  { id: 'solver-ready', label: 'Produce a solver-ready 3D case', detail: 'Check geometry against the verified 3D NACA 0012 case and decide what to verify.' },
];

export const INTENT_DELIVERABLES: IntentOption<IntentDeliverable>[] = [
  { id: 'report', label: 'Screening report + envelope', detail: 'Envelope CSV, HTML report, JSON manifest and assumptions ledger.' },
  { id: 'solver', label: '3D solver verification', detail: 'Preflight review and handoff to the local OpenFOAM 3D Lab.' },
  { id: 'both', label: 'Screen first, then verify', detail: 'Review geometry, export the screening report, then open the solver preflight.' },
];

export interface HydroInputs {
  speedKnots: number;
  aoaDeg: number;
  depthMeters: number;
  spanMeters: number;
  chordMeters: number;
  waterTempC: number;
  salinityPsu: number;
}

export interface CpStation {
  xc: number;
  cpUpper: number;
  cpLower: number;
}

export interface HydroMetrics {
  rho: number;
  nu: number;
  vaporPressurePa: number;
  vMs: number;
  q: number;
  sigma: number;
  reynolds: number;
  area: number;
  aspectRatio: number;
  cl: number;
  cd: number;
  liftN: number;
  dragN: number;
  liftKgf: number;
  ldRatio: number;
  negCpMin: number;
  cavitating: boolean;
  margin: number;
  stations: CpStation[];
}

export interface OperatingPoint {
  speedKnots: number;
  aoaDeg: number;
  depthMeters: number;
  reynolds: number;
  sigma: number;
  cl: number;
  cd: number;
  ldRatio: number;
  liftN: number;
  dragN: number;
  negCpMin: number;
  margin: number;
  cavitating: boolean;
  meetsLiftTarget: boolean;
}

export interface SolverCaseFact {
  case_id: string;
  label: string;
  chordM: number;
  spanM: number;
  aoaDeg: number;
  speedMs: number;
  densityKgM3: number;
  nuM2S: number;
  referenceAreaM2: number;
  endTime: number;
  meshPoints: number;
  meshCells: number;
  checkMeshOk: boolean;
  maxNonOrtho: number;
  maxSkewness: number;
  cd: number;
  cl: number;
  dragN: number;
  liftN: number;
  jobId: string;
  evidenceFile: string;
  solver: string;
  turbulenceModel: string;
  note: string;
}

export interface SolverRunSummary {
  jobId: string;
  caseId: string;
  status: string;
  source: string;
  nPoints?: number;
  nCells?: number;
  cd?: number;
  cl?: number;
  dragN?: number;
  liftN?: number;
  referenceAreaM2?: number;
  analyzedAt?: string;
}

export interface CaseCompatibility {
  withinVerifiedEnvelope: boolean;
  depthModelled: boolean;
  deltas: Array<{ name: string; study: number; solver: number; unit: string; within: boolean }>;
  caveats: string[];
}

export const STUDY_USE_CASES: Record<StudyUseCase, StudyBrief> = {
  'e-foil': {
    useCase: 'e-foil',
    label: 'e-Foil Cruiser',
    craftMassKg: 95,
    speedKnotsMin: 16,
    speedKnotsMax: 24,
    depthMeters: 0.65,
    waterTempC: 18,
    salinityPsu: 35,
    spanMeters: 0.92,
    chordMeters: 0.14,
    aoaDeg: 4.5,
    intentDecision: 'balanced',
    intentDeliverable: 'both',
  },
  racing: {
    useCase: 'racing',
    label: 'High-Speed Racing T-Foil',
    craftMassKg: 240,
    speedKnotsMin: 34,
    speedKnotsMax: 42,
    depthMeters: 1.1,
    waterTempC: 16,
    salinityPsu: 35,
    spanMeters: 1.65,
    chordMeters: 0.16,
    aoaDeg: 2.6,
    intentDecision: 'speed',
    intentDeliverable: 'both',
  },
  auv: {
    useCase: 'auv',
    label: 'Subsea AUV Hydroplane',
    craftMassKg: 60,
    speedKnotsMin: 4,
    speedKnotsMax: 12,
    depthMeters: 15,
    waterTempC: 10,
    salinityPsu: 35,
    spanMeters: 0.65,
    chordMeters: 0.12,
    aoaDeg: 5.5,
    intentDecision: 'efficiency',
    intentDeliverable: 'both',
  },
};

export const SOLVER_CASE_FACT: SolverCaseFact = {
  case_id: 'hydrofoil',
  label: '3D NACA 0012 hydrofoil (1 m chord, 2 m span)',
  chordM: 1,
  spanM: 2,
  aoaDeg: 4,
  speedMs: 11.3,
  densityKgM3: 1025,
  nuM2S: 1e-6,
  referenceAreaM2: 2,
  endTime: 300,
  meshPoints: 62815,
  meshCells: 56463,
  checkMeshOk: true,
  maxNonOrtho: 31.1413,
  maxSkewness: 0.856536,
  cd: 0.04053772,
  cl: 0.22560633,
  dragN: 5305.6682,
  liftN: 29527.86384,
  jobId: '3c9e1382-c0e6-477d-8c1b-a059474953c3',
  evidenceFile: 'docs/evidence/external-case-hydrofoil.json',
  solver: 'OpenFOAM v2312 simpleFoam + snappyHexMesh',
  turbulenceModel: 'kEpsilon',
  note: 'Steady RANS screening evidence only; not cavitation, structural, or class certification.',
};

const KNOT_TO_MS = 0.514444;
const GRAVITY = 9.80665;

export function waterDensity(tempC: number, salinityPsu: number): number {
  const t = Math.min(40, Math.max(0, tempC));
  const s = Math.min(45, Math.max(0, salinityPsu));
  const fresh = 1000 * (1 - ((t + 288.9414) / (508929.2 * (t + 68.12963))) * (t - 3.9863) ** 2);
  return fresh + 0.78 * s;
}

export function waterKinematicViscosity(tempC: number, density: number): number {
  const t = Math.min(40, Math.max(0, tempC));
  const mu = 2.414e-5 * 10 ** (247.8 / (t + 133.15));
  return mu / density;
}

export function vaporPressurePa(tempC: number): number {
  return 610.78 * Math.exp((17.27 * tempC) / (tempC + 237.3));
}

export function computeHydroMetrics(p: HydroInputs): HydroMetrics {
  const rho = waterDensity(p.waterTempC, p.salinityPsu);
  const nu = waterKinematicViscosity(p.waterTempC, rho);
  const pv = vaporPressurePa(p.waterTempC);
  const vMs = p.speedKnots * KNOT_TO_MS;
  const q = 0.5 * rho * vMs * vMs;
  const pAtm = 101325;
  const pLocal = pAtm + rho * GRAVITY * p.depthMeters;
  const sigma = q > 1 ? (pLocal - pv) / q : 99.9;
  const area = p.spanMeters * p.chordMeters;
  const aspectRatio = p.spanMeters / Math.max(0.05, p.chordMeters);
  const alphaRad = (p.aoaDeg * Math.PI) / 180;
  const alphaZeroLift = (-2.2 * Math.PI) / 180;
  const cl2d = 2 * Math.PI * (alphaRad - alphaZeroLift);
  const cl = cl2d / (1 + 2 / Math.max(1.5, aspectRatio));
  const cd0 = 0.0115;
  const cdi = (cl * cl) / (Math.PI * 0.88 * Math.max(1.5, aspectRatio));
  const cd = cd0 + cdi;
  const liftN = q * area * cl;
  const dragN = q * area * cd;
  const reynolds = (vMs * p.chordMeters) / nu;
  const negCpMin = Math.max(0.15, 0.38 + 0.72 * Math.abs(cl) + 0.045 * Math.max(0, p.aoaDeg - 4) ** 1.35);
  const cavitating = negCpMin >= sigma;
  const margin = sigma - negCpMin;
  const stations = Array.from({ length: 25 }, (_, i) => {
    const xc = i / 24;
    const lePeak = Math.exp(-(((xc - 0.12) / 0.14) ** 2));
    const midBody = Math.sin(Math.PI * xc);
    return {
      xc,
      cpUpper: -(negCpMin * lePeak + 0.42 * cl * midBody * (1 - xc)),
      cpLower: 0.35 * cl * (1 - xc * 0.85) - 0.12 * midBody,
    };
  });
  return {
    rho, nu, vaporPressurePa: pv, vMs, q, sigma, reynolds, area, aspectRatio,
    cl, cd, liftN, dragN, liftKgf: liftN / GRAVITY,
    ldRatio: cd > 0 ? cl / cd : 0, negCpMin, cavitating, margin, stations,
  };
}

export function caseCompatibility(brief: StudyBrief, fact: SolverCaseFact = SOLVER_CASE_FACT): CaseCompatibility {
  const solverSpeedKnots = fact.speedMs / KNOT_TO_MS;
  const checks = [
    { name: 'Chord', study: brief.chordMeters, solver: fact.chordM, unit: 'm', tol: 0.05 },
    { name: 'Span', study: brief.spanMeters, solver: fact.spanM, unit: 'm', tol: 0.05 },
    { name: 'Angle of attack', study: brief.aoaDeg, solver: fact.aoaDeg, unit: '°', tol: 0.5 },
    { name: 'Free-stream speed', study: (brief.speedKnotsMin + brief.speedKnotsMax) / 2, solver: solverSpeedKnots, unit: 'kt', tol: 0.05 },
  ];
  const deltas = checks.map((c) => ({
    name: c.name,
    study: c.study,
    solver: c.solver,
    unit: c.unit,
    within: Math.abs(c.study - c.solver) <= Math.max(c.tol, Math.abs(c.solver) * c.tol),
  }));
  const caveats = [
    'The live 3D case uses a fixed NACA 0012 wing, not the study geometry.',
    'The live case has no free surface, ventilation, cavitation model, or strut/tail.',
    'Submergence depth changes the cavitation screening number but not the solved mesh.',
    'No structural, material, or class-rule check is included.',
  ];
  return {
    withinVerifiedEnvelope: deltas.every((d) => d.within),
    depthModelled: false,
    deltas,
    caveats,
  };
}

export function requiredLiftN(brief: StudyBrief): number {
  return brief.craftMassKg * GRAVITY;
}

export interface DeducedIntent {
  decisionLabel: string;
  deliverableLabel: string;
  summary: string;
  recommendation: string;
  nextStep: 'geometry' | 'envelope' | 'solver';
  nextLabel: string;
  caveat: string;
}

export function deduceIntent(brief: StudyBrief): DeducedIntent {
  const envelope = buildOperatingEnvelope(brief);
  const compatibility = caseCompatibility(brief);
  const safe = envelope.filter((p) => !p.cavitating);
  const liftMet = envelope.filter((p) => p.meetsLiftTarget).length;
  const maxSafeKnots = safe.reduce((max, p) => Math.max(max, p.speedKnots), 0);
  const pool = safe.length ? safe : envelope;
  const bestLd = pool.reduce((best, p) => (p.ldRatio > best.ldRatio ? p : best), pool[0]);
  const decision = INTENT_DECISIONS.find((d) => d.id === brief.intentDecision) ?? INTENT_DECISIONS[0];
  const deliverable = INTENT_DELIVERABLES.find((d) => d.id === brief.intentDeliverable) ?? INTENT_DELIVERABLES[0];
  let summary: string;
  if (brief.intentDecision === 'speed') {
    summary = safe.length
      ? `Highest screened cavitation-safe speed is ${maxSafeKnots.toFixed(1)} kt at the current angle of attack.`
      : 'No screened point is cavitation-free; reduce speed or angle of attack, or increase submergence depth.';
  } else if (brief.intentDecision === 'efficiency') {
    summary = safe.length
      ? `Best non-cavitating L/D is ${bestLd.ldRatio.toFixed(1)} at ${bestLd.speedKnots.toFixed(1)} kt / ${bestLd.aoaDeg.toFixed(1)}° (${bestLd.liftN.toFixed(0)} N lift).`
      : `No screened point clears cavitation; highest raw L/D is ${bestLd.ldRatio.toFixed(1)} but the envelope needs revision.`;
  } else if (brief.intentDecision === 'solver-ready') {
    summary = compatibility.withinVerifiedEnvelope
      ? 'Study geometry is within the verified 3D NACA 0012 envelope; the fixed solver case is a fair screening reference.'
      : 'Study geometry differs from the fixed verified 3D case; do not transfer its coefficients to this design.';
  } else {
    summary = `${safe.length}/${envelope.length} envelope points clear cavitation and ${liftMet}/${envelope.length} meet the ${requiredLiftN(brief).toFixed(0)} N lift target.`;
  }
  const solverFirst = brief.intentDeliverable === 'solver' || brief.intentDecision === 'solver-ready';
  const nextStep: DeducedIntent['nextStep'] = solverFirst ? 'solver' : 'envelope';
  const nextLabel = solverFirst ? 'Open 3D Lab with study inputs' : 'Compute envelope';
  const recommendation =
    brief.intentDeliverable === 'report'
      ? 'Export the envelope CSV, HTML screening report and JSON manifest.'
      : brief.intentDeliverable === 'solver'
        ? 'Review the preflight, export the report, then run the verified 3D case in the Lab.'
        : 'Compute the envelope, export the screening report, then open the 3D Lab with these inputs.';
  const caveat =
    brief.intentDecision === 'solver-ready' && !compatibility.withinVerifiedEnvelope
      ? 'The fixed 3D case differs from this study geometry; parametric case generation is still outstanding.'
      : 'Screening only: no cavitation extent, structural, or class-rule certification is implied.';
  return {
    decisionLabel: decision.label,
    deliverableLabel: deliverable.label,
    summary,
    recommendation,
    nextStep,
    nextLabel,
    caveat,
  };
}

export function normalizeStudyBrief(raw: unknown): StudyBrief {
  const fallback = STUDY_USE_CASES['e-foil'];
  if (!raw || typeof raw !== 'object') return { ...fallback };
  const value = raw as Partial<StudyBrief>;
  const useCase = typeof value.useCase === 'string' && value.useCase in STUDY_USE_CASES
    ? value.useCase as StudyUseCase
    : 'e-foil';
  const template = STUDY_USE_CASES[useCase];
  const number = (input: unknown, base: number, min: number, max: number): number =>
    typeof input === 'number' && Number.isFinite(input) ? Math.min(max, Math.max(min, input)) : base;
  const decision = INTENT_DECISIONS.some((d) => d.id === value.intentDecision)
    ? value.intentDecision as IntentDecision
    : template.intentDecision;
  const deliverable = INTENT_DELIVERABLES.some((d) => d.id === value.intentDeliverable)
    ? value.intentDeliverable as IntentDeliverable
    : template.intentDeliverable;
  const speedMin = number(value.speedKnotsMin, template.speedKnotsMin, 4, 47);
  const speedMax = Math.max(speedMin + 1, number(value.speedKnotsMax, template.speedKnotsMax, 5, 48));
  return {
    ...template,
    useCase,
    label: template.label,
    craftMassKg: number(value.craftMassKg, template.craftMassKg, 1, 5000),
    speedKnotsMin: speedMin,
    speedKnotsMax: Math.min(48, speedMax),
    depthMeters: number(value.depthMeters, template.depthMeters, 0.15, 20),
    waterTempC: number(value.waterTempC, template.waterTempC, 0, 40),
    salinityPsu: number(value.salinityPsu, template.salinityPsu, 0, 45),
    spanMeters: number(value.spanMeters, template.spanMeters, 0.4, 2.2),
    chordMeters: number(value.chordMeters, template.chordMeters, 0.08, 0.35),
    aoaDeg: number(value.aoaDeg, template.aoaDeg, -2, 12),
    intentDecision: decision,
    intentDeliverable: deliverable,
  };
}

export function buildOperatingEnvelope(brief: StudyBrief): OperatingPoint[] {
  const targetLift = requiredLiftN(brief);
  const speeds = [brief.speedKnotsMin, (brief.speedKnotsMin + brief.speedKnotsMax) / 2, brief.speedKnotsMax];
  const aoas = [brief.aoaDeg - 2, brief.aoaDeg, brief.aoaDeg + 2];
  const points: OperatingPoint[] = [];
  for (const speedKnots of speeds) {
    for (const aoaDeg of aoas) {
      const m = computeHydroMetrics({
        speedKnots, aoaDeg, depthMeters: brief.depthMeters,
        spanMeters: brief.spanMeters, chordMeters: brief.chordMeters,
        waterTempC: brief.waterTempC, salinityPsu: brief.salinityPsu,
      });
      points.push({
        speedKnots, aoaDeg, depthMeters: brief.depthMeters,
        reynolds: m.reynolds, sigma: m.sigma, cl: m.cl, cd: m.cd,
        ldRatio: m.ldRatio, liftN: m.liftN, dragN: m.dragN,
        negCpMin: m.negCpMin, margin: m.margin, cavitating: m.cavitating,
        meetsLiftTarget: m.liftN >= targetLift,
      });
    }
  }
  return points;
}

export function studyVerdict(brief: StudyBrief, points: OperatingPoint[], compatibility: CaseCompatibility): {
  level: 'pass' | 'caution' | 'fail';
  text: string;
} {
  const cav = points.filter((p) => p.cavitating).length;
  const lift = points.filter((p) => p.meetsLiftTarget).length;
  if (cav > points.length / 2 || lift === 0) {
    return {
      level: 'fail',
      text: `${brief.useCase} screening does not clear the operating envelope: revise span, chord, depth, or speed range before requesting a solver run.`,
    };
  }
  if (cav > 0 || !compatibility.withinVerifiedEnvelope) {
    return {
      level: 'caution',
      text: 'Partial screening clearance: cavitation or geometry mismatch remains; treat the verified 3D case as reference evidence, not this design.',
    };
  }
  return {
    level: 'pass',
    text: 'Screening envelope clears the stated lift and cavitation checks, subject to solver, structural, and model-test verification.',
  };
}

export function assumptionsLedger(brief: StudyBrief): Array<{ topic: string; value: string; consequence: string }> {
  const m = computeHydroMetrics({
    speedKnots: (brief.speedKnotsMin + brief.speedKnotsMax) / 2,
    aoaDeg: brief.aoaDeg, depthMeters: brief.depthMeters,
    spanMeters: brief.spanMeters, chordMeters: brief.chordMeters,
    waterTempC: brief.waterTempC, salinityPsu: brief.salinityPsu,
  });
  return [
    { topic: 'Water properties', value: `${m.rho.toFixed(1)} kg/m³, ν ${m.nu.toExponential(2)} m²/s, p_v ${m.vaporPressurePa.toFixed(0)} Pa at ${brief.waterTempC} °C, ${brief.salinityPsu} PSU`, consequence: 'Sets q, Reynolds number, and cavitation number.' },
    { topic: 'Screening aerodynamics', value: `2D thin-airfoil Cl slope corrected by AR ${m.aspectRatio.toFixed(1)}; Cd0 0.0115 plus induced drag`, consequence: 'Fast estimate only; no transition, separation, or cavitation physics.' },
    { topic: 'Cavitation indicator', value: `-Cp,min ≥ σ`, consequence: 'Inception indicator from non-cavitating pressure; does not predict cavity extent or erosion.' },
    { topic: 'Structural scope', value: 'No thickness, material, laminate, or bending calculation', consequence: 'Cannot certify strength or class compliance.' },
    { topic: 'Solver case boundary', value: `${SOLVER_CASE_FACT.case_id}: NACA 0012, 1 m × 2 m, 4°, 11.3 m/s, steady k-epsilon`, consequence: 'Verified single-run evidence, not a validated design model.' },
  ];
}

function esc(value: unknown): string {
  return String(value).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[c] || c);
}

export function buildReportHtml(
  brief: StudyBrief,
  points: OperatingPoint[],
  solverRun?: SolverRunSummary | null,
): string {
  const compat = caseCompatibility(brief);
  const verdict = studyVerdict(brief, points, compat);
  const mid = computeHydroMetrics({
    speedKnots: (brief.speedKnotsMin + brief.speedKnotsMax) / 2,
    aoaDeg: brief.aoaDeg, depthMeters: brief.depthMeters,
    spanMeters: brief.spanMeters, chordMeters: brief.chordMeters,
    waterTempC: brief.waterTempC, salinityPsu: brief.salinityPsu,
  });
  const target = requiredLiftN(brief);
  const intent = deduceIntent(brief);
  const now = new Date().toISOString();
  const envelopeRows = points.map((p) => `<tr>
    <td>${p.speedKnots.toFixed(1)}</td><td>${p.aoaDeg.toFixed(1)}</td>
    <td>${p.liftN.toFixed(0)}</td><td>${p.dragN.toFixed(1)}</td>
    <td>${p.ldRatio.toFixed(1)}</td><td>${p.reynolds.toFixed(0)}</td>
    <td>${p.sigma.toFixed(2)}</td><td>${p.negCpMin.toFixed(2)}</td>
    <td>${p.cavitating ? 'Inception' : 'Clear'}</td>
    <td>${p.meetsLiftTarget ? 'Yes' : 'No'}</td></tr>`).join('\n');
  const deltaRows = compat.deltas.map((d) => `<tr>
    <td>${esc(d.name)}</td><td>${d.study.toFixed(2)} ${esc(d.unit)}</td>
    <td>${d.solver.toFixed(2)} ${esc(d.unit)}</td>
    <td>${d.within ? 'Within 5%' : 'Outside verified envelope'}</td></tr>`).join('\n');
  const ledgerRows = assumptionsLedger(brief).map((a) => `<tr>
    <td>${esc(a.topic)}</td><td>${esc(a.value)}</td><td>${esc(a.consequence)}</td></tr>`).join('\n');
  const solverSection = solverRun
    ? `<p>Completing job <code>${esc(solverRun.jobId)}</code> (${esc(solverRun.caseId)}, ${esc(solverRun.status)}): Cd ${solverRun.cd?.toFixed(5) ?? '—'}, Cl ${solverRun.cl?.toFixed(5) ?? '—'}, reference area ${solverRun.referenceAreaM2?.toFixed(2) ?? '—'} m², source <code>${esc(solverRun.source || 'openfoam')}</code>.</p>`
    : `<p>No completed solver job is attached. The verified reference run <code>${esc(SOLVER_CASE_FACT.jobId)}</code> produced Cd ${SOLVER_CASE_FACT.cd.toFixed(5)}, Cl ${SOLVER_CASE_FACT.cl.toFixed(5)} on a different geometry; do not transfer those coefficients to this study.</p>`;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(brief.label)} — Hydrofoil Screening Deliverable</title>
<style>
body{margin:0;background:#061320;color:#E2F4FF;font:15px/1.6 Inter,system-ui,sans-serif}
main{max-width:1020px;margin:0 auto;padding:32px 24px 64px}
h1{font-size:1.9rem;margin:0 0 8px;color:#F0F9FF}h2{font-size:1.15rem;margin:32px 0 12px;color:#38BDF8}
p{color:#B8D8E6}.badge{display:inline-block;padding:4px 12px;border-radius:999px;font-weight:600;font-size:.85rem;border:1px solid}
.pass{background:rgba(16,185,129,.14);border-color:#059669;color:#6EE7B7}
.caution{background:rgba(250,204,21,.14);border-color:#CA8A04;color:#FDE047}
.fail{background:rgba(249,115,22,.16);border-color:#EA580C;color:#FDBA74}
.meta{font-size:.82rem;color:#7FB6D4}table{width:100%;border-collapse:collapse;margin:12px 0;font-size:.86rem}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #16324F}
th{color:#7DD3FC;font-weight:600}tr:nth-child(even){background:rgba(8,26,44,.6)}
code{background:#0F2942;padding:1px 5px;border-radius:4px;color:#BAE6FD}
ul{margin:8px 0 0 20px;color:#B8D8E6}li{margin:4px 0}footer{margin-top:40px;border-top:1px solid #16324F;padding-top:16px;color:#7FB6D4;font-size:.8rem}
</style></head><body><main>
<h1>${esc(brief.label)} — Hydrofoil Screening Deliverable</h1>
<p class="meta">Generated ${esc(now)} · FOIL.CFD · Study provenance: screening model + verified 3D reference case · Not a design certification</p>
<p><span class="badge ${verdict.level}">${verdict.level.toUpperCase()}</span> ${esc(verdict.text)}</p>
<p class="meta"><strong>Deduced intent:</strong> ${esc(intent.decisionLabel)} · ${esc(intent.deliverableLabel)} — ${esc(intent.summary)} ${esc(intent.recommendation)}</p>
<h2>1. Study inputs and derived quantities</h2>
<table><tbody>
<tr><th>Use case</th><td>${esc(brief.useCase)}</td><th>Craft mass</th><td>${brief.craftMassKg} kg (reference lift ${target.toFixed(0)} N)</td></tr>
<tr><th>Speed range</th><td>${brief.speedKnotsMin}–${brief.speedKnotsMax} kt (${(brief.speedKnotsMin * KNOT_TO_MS).toFixed(2)}–${(brief.speedKnotsMax * KNOT_TO_MS).toFixed(2)} m/s)</td><th>Depth</th><td>${brief.depthMeters.toFixed(2)} m</td></tr>
<tr><th>Span × chord</th><td>${brief.spanMeters.toFixed(2)} m × ${brief.chordMeters.toFixed(2)} m (A ${mid.area.toFixed(3)} m², AR ${mid.aspectRatio.toFixed(1)})</td><th>Angle of attack</th><td>${brief.aoaDeg.toFixed(1)}°</td></tr>
<tr><th>Water</th><td>${brief.waterTempC} °C, ${brief.salinityPsu} PSU → ρ ${mid.rho.toFixed(1)} kg/m³, ν ${mid.nu.toExponential(2)} m²/s</td><th>Mid-speed Re / σ</th><td>${mid.reynolds.toFixed(0)} / ${mid.sigma.toFixed(2)}</td></tr>
</tbody></table>
<h2>2. Operating envelope (screening)</h2>
<table><thead><tr><th>kt</th><th>α°</th><th>Lift N</th><th>Drag N</th><th>L/D</th><th>Re</th><th>σ</th><th>−Cp,min</th><th>Cavitation</th><th>Lift ≥ target</th></tr></thead><tbody>${envelopeRows}</tbody></table>
<h2>3. Assumptions ledger</h2>
<table><thead><tr><th>Topic</th><th>Value</th><th>Consequence</th></tr></thead><tbody>${ledgerRows}</tbody></table>
<h2>4. Verified 3D solver evidence and delta</h2>
<p>Reference case <code>${esc(SOLVER_CASE_FACT.case_id)}</code> (${esc(SOLVER_CASE_FACT.solver)}, ${esc(SOLVER_CASE_FACT.turbulenceModel)}, ${SOLVER_CASE_FACT.endTime} iterations): ${SOLVER_CASE_FACT.meshPoints} points / ${SOLVER_CASE_FACT.meshCells} cells, checkMesh OK (max non-orthogonality ${SOLVER_CASE_FACT.maxNonOrtho}, max skewness ${SOLVER_CASE_FACT.maxSkewness}), Cd ${SOLVER_CASE_FACT.cd.toFixed(5)}, Cl ${SOLVER_CASE_FACT.cl.toFixed(5)}, Aref ${SOLVER_CASE_FACT.referenceAreaM2} m² (${esc(SOLVER_CASE_FACT.evidenceFile)}).</p>
<table><thead><tr><th>Quantity</th><th>Study</th><th>Verified case</th><th>Status</th></tr></thead><tbody>${deltaRows}</tbody></table>
${solverSection}
<h2>5. What is not modelled</h2>
<ul>${compat.caveats.map((c) => `<li>${esc(c)}</li>`).join('')}</ul>
<h2>6. Recommended next actions</h2>
<ul>
<li>Generate a parametric STL and OpenFOAM case for the study geometry, then verify mesh independence (three refinement levels, Grid Convergence Index per ITTC 7.5-03-01-01).</li>
<li>Add a cavitation-capable or transition-aware solver before claiming inception margins; correlate with water-tunnel or model-test data.</li>
<li>Run a structural bending/material check against the solved pressure distribution and applicable rules (for example IMO HSC Code / DNV HSLC for foiling craft).</li>
<li>Have a qualified engineer review the assumptions and uncertainty before using any number for design or certification.</li>
</ul>
<footer>Sources: MIT OCW 2.23 Hydrofoils and Propellers (−Cp,min vs σ); HISWA 2024 Foil Design JIP (Pareto, cavitation buckets, structural constraints); ASME V&amp;V 20; NASA CFD Vision 2030; ITTC 7.5-03-01-01 uncertainty analysis; DNV/Artemis EF-24 certification MOU. Local-first report generated by FOIL.CFD.</footer>
</main></body></html>`;
}

export function buildReportManifest(
  brief: StudyBrief,
  points: OperatingPoint[],
  solverRun?: SolverRunSummary | null,
): Record<string, unknown> {
  const compat = caseCompatibility(brief);
  return {
    schemaVersion: 'foil-study-brief/1',
    generatedAt: new Date().toISOString(),
    product: 'FOIL.CFD',
    verdict: studyVerdict(brief, points, compat),
    intent: deduceIntent(brief),
    brief,
    requiredLiftN: requiredLiftN(brief),
    assumptions: assumptionsLedger(brief),
    operatingEnvelope: points,
    verifiedCase: SOLVER_CASE_FACT,
    compatibility: compat,
    attachedSolverRun: solverRun ?? null,
    limitations: compat.caveats,
    notCodeCompliant: true,
  };
}

export function downloadBlob(content: string, filename: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function slugify(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
}
