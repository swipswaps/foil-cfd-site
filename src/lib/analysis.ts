export interface ForceSummary {
  source?: string;
  path?: string;
  samples?: number;
  time?: number;
  force_n?: Array<number | null>;
  drag_n?: number | null;
  lift_n?: number | null;
  drag_axis?: string;
  lift_axis?: string;
  dynamic_pressure_pa?: number | null;
  reference_area_m2?: number | null;
  drag_coefficient?: number | null;
  lift_coefficient?: number | null;
}

export interface ForceCoefficientSummary {
  source?: string;
  path?: string;
  time?: number | null;
  Cd?: number | null;
  Cl?: number | null;
  Cm?: number | null;
}

export interface JobResidual {
  initial?: number | null;
  final?: number | null;
  iterations?: number;
}

export interface JobContinuity {
  local?: number | null;
  global?: number | null;
  cumulative?: number | null;
}

export interface JobProgress {
  time?: number | null;
  cd?: number | null;
  cl?: number | null;
  force_rows?: number;
  log_bytes?: number;
  log_age_s?: number | null;
  newest_time_dir?: number | null;
  tool?: string | null;
  residuals?: Record<string, JobResidual>;
  continuity?: JobContinuity | null;
  execution_time?: number | null;
  clock_time?: number | null;
  courant?: { mean?: number | null; max?: number | null } | null;
  application?: string[];
  warnings?: string[];
  errors?: string[];
}

export interface JobSystem {
  elapsed_s?: number | null;
  timeout_s?: number | null;
  timeout_remaining_s?: number | null;
  log_bytes?: number;
  log_age_s?: number | null;
  load1?: number | null;
  mem_available_kb?: number | null;
  mem_total_kb?: number | null;
  disk_free_gb?: number | null;
  pid?: number | null;
  proc_state?: string | null;
  proc_rss_kb?: number | null;
  proc_cpu_s?: number | null;
}

export interface JobEvent {
  at?: string;
  kind?: string;
  level?: 'info' | 'warn' | 'error' | 'ok' | string;
  event?: string;
  tool?: string | null;
  phase?: string;
  status?: string;
  rc?: number;
  message?: string;
  time?: number | null;
  cd?: number | null;
  cl?: number | null;
  force_rows?: number;
  log_bytes?: number;
  log_age_s?: number | null;
  idle_s?: number;
  log_tail?: string;
  application?: string[];
  system?: JobSystem | null;
  residuals?: Record<string, JobResidual>;
  continuity?: JobContinuity | null;
  execution_time?: number | null;
  timeout_s?: number;
  elapsed_s?: number;
  error?: string;
}

export interface JobTelemetry {
  status?: string;
  tool?: string | null;
  kind?: string | null;
  synthetic?: boolean;
  progress?: JobProgress | null;
  system?: JobSystem | null;
  stalled?: boolean;
  stall_seconds?: number;
  last_progress_at?: number | null;
  log_tail?: string;
  events?: JobEvent[];
  started_at?: number | null;
}

export interface JobAnalysis {
  source?: string;
  n_points?: number;
  n_cells?: number;
  point_fields?: string[];
  cell_fields?: string[];
  velocity_magnitude_mean?: number;
  velocity_magnitude_max?: number;
  note?: string;
  forces?: ForceSummary;
  force_coefficients?: ForceCoefficientSummary;
}

function num(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

/**
 * One-line, user-facing summary of a completed job's analysis payload.
 *
 * Force coefficients are shown only with the reference area that produced them
 * (NASA: drag coefficients are reported against many different areas), and a
 * coefficient file is preferred over a recomputed one when the case writes it.
 */
export function summarizeAnalysis(a: JobAnalysis): string {
  const parts: string[] = [];
  if (a.source) parts.push(`source ${a.source}`);
  if (typeof a.n_points === 'number') parts.push(`${a.n_points} points`);
  if (typeof a.n_cells === 'number') parts.push(`${a.n_cells} cells`);
  const fields = Array.isArray(a.point_fields) && a.point_fields.length > 0
    ? a.point_fields
    : Array.isArray(a.cell_fields)
    ? a.cell_fields
    : [];
  if (fields.length > 0) parts.push(`fields ${fields.join(', ')}`);
  if (typeof a.velocity_magnitude_mean === 'number' && typeof a.velocity_magnitude_max === 'number') {
    parts.push(`|U| mean ${a.velocity_magnitude_mean.toFixed(2)}, max ${a.velocity_magnitude_max.toFixed(2)}`);
  }

  const coefs = a.force_coefficients;
  if (coefs && (num(coefs.Cd) || num(coefs.Cl))) {
    const cd = num(coefs.Cd) ? coefs.Cd.toFixed(3) : '—';
    const cl = num(coefs.Cl) ? coefs.Cl.toFixed(3) : '—';
    parts.push(`Cd ${cd}, Cl ${cl} (forceCoeffs)`);
  } else if (a.forces) {
    const f = a.forces;
    if (num(f.drag_coefficient) || num(f.lift_coefficient)) {
      const cd = num(f.drag_coefficient) ? f.drag_coefficient.toFixed(3) : '—';
      const cl = num(f.lift_coefficient) ? f.lift_coefficient.toFixed(3) : '—';
      const area = num(f.reference_area_m2) ? `, A ${f.reference_area_m2} m²` : '';
      parts.push(`Cd ${cd}, Cl ${cl}${area}`);
    } else if (num(f.drag_n) || num(f.lift_n)) {
      const drag = num(f.drag_n) ? f.drag_n.toFixed(1) : '—';
      const lift = num(f.lift_n) ? f.lift_n.toFixed(1) : '—';
      parts.push(`drag ${drag} N, lift ${lift} N (no reference area)`);
    }
  }

  return parts.join(' · ');
}
