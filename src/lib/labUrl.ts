export interface LabUrlState {
  field?: string;
  naca?: string;
  speed?: number;
  flow?: boolean;
  rotX?: number;
  rotY?: number;
  rotZ?: number;
  job?: string;
  useCase?: 'e-foil' | 'racing' | 'auv';
  mass?: number;
  sMin?: number;
  sMax?: number;
  depth?: number;
  temp?: number;
  salinity?: number;
  span?: number;
  chord?: number;
  aoa?: number;
  decision?: 'balanced' | 'speed' | 'efficiency' | 'solver-ready';
  deliverable?: 'report' | 'solver' | 'both';
}

const FIELD = /^[A-Za-z_][A-Za-z0-9_]{0,31}$/;
const NACA = /^\d{4}$/;
const JOB = /^[A-Za-z0-9_-]{1,64}$/;
const USE_CASE = /^(e-foil|racing|auv)$/;
const DECISION = /^(balanced|speed|efficiency|solver-ready)$/;
const DELIVERABLE = /^(report|solver|both)$/;

function numberIn(value: string | null, lo: number, hi: number): number | undefined {
  if (value == null || value === '') return undefined;
  const n = Number(value);
  if (!Number.isFinite(n)) return undefined;
  return Math.min(hi, Math.max(lo, n));
}

/** Read the shareable lab state from a query string. Invalid values are dropped. */
export function parseLabUrl(search: string): LabUrlState {
  const params = new URLSearchParams(search);
  const field = params.get('field');
  const naca = params.get('naca');
  const job = params.get('job');
  const flow = params.get('flow');
  const useCase = params.get('useCase');
  const decision = params.get('decision');
  const deliverable = params.get('deliverable');
  return {
    field: field && FIELD.test(field) ? field : undefined,
    naca: naca && NACA.test(naca) ? naca : undefined,
    job: job && JOB.test(job) ? job : undefined,
    speed: numberIn(params.get('speed'), 0.5, 5),
    flow: flow === '1' ? true : flow === '0' ? false : undefined,
    rotX: numberIn(params.get('rx'), -180, 180),
    rotY: numberIn(params.get('ry'), -180, 180),
    rotZ: numberIn(params.get('rz'), -180, 180),
    useCase: useCase && USE_CASE.test(useCase) ? useCase as LabUrlState['useCase'] : undefined,
    mass: numberIn(params.get('mass'), 1, 5000),
    sMin: numberIn(params.get('sMin'), 1, 60),
    sMax: numberIn(params.get('sMax'), 2, 60),
    depth: numberIn(params.get('depth'), 0.1, 100),
    temp: numberIn(params.get('temp'), 0, 40),
    salinity: numberIn(params.get('salinity'), 0, 45),
    span: numberIn(params.get('span'), 0.2, 10),
    chord: numberIn(params.get('chord'), 0.05, 5),
    aoa: numberIn(params.get('aoa'), -10, 20),
    decision: decision && DECISION.test(decision) ? decision as LabUrlState['decision'] : undefined,
    deliverable: deliverable && DELIVERABLE.test(deliverable) ? deliverable as LabUrlState['deliverable'] : undefined,
  };
}

/**
 * Compose a query string for the lab state. Defaults are omitted so an untouched
 * visit keeps a clean URL; only non-default state is written.
 */
export function buildLabSearch(state: LabUrlState): string {
  const params = new URLSearchParams();
  if (state.field && state.field !== 'p') params.set('field', state.field);
  if (state.naca) params.set('naca', state.naca);
  if (state.speed !== undefined && Math.abs(state.speed - 2) > 1e-9) {
    params.set('speed', state.speed.toFixed(1));
  }
  if (state.flow === false) params.set('flow', '0');
  if (state.rotX) params.set('rx', state.rotX.toFixed(0));
  if (state.rotY) params.set('ry', state.rotY.toFixed(0));
  if (state.rotZ) params.set('rz', state.rotZ.toFixed(0));
  if (state.job) params.set('job', state.job);
  if (state.useCase) params.set('useCase', state.useCase);
  if (state.mass !== undefined) params.set('mass', state.mass.toFixed(0));
  if (state.sMin !== undefined) params.set('sMin', state.sMin.toFixed(1));
  if (state.sMax !== undefined) params.set('sMax', state.sMax.toFixed(1));
  if (state.depth !== undefined) params.set('depth', state.depth.toFixed(2));
  if (state.temp !== undefined) params.set('temp', state.temp.toFixed(0));
  if (state.salinity !== undefined) params.set('salinity', state.salinity.toFixed(0));
  if (state.span !== undefined) params.set('span', state.span.toFixed(2));
  if (state.chord !== undefined) params.set('chord', state.chord.toFixed(2));
  if (state.aoa !== undefined) params.set('aoa', state.aoa.toFixed(1));
  if (state.decision) params.set('decision', state.decision);
  if (state.deliverable) params.set('deliverable', state.deliverable);
  const query = params.toString();
  return query ? `?${query}` : '';
}
