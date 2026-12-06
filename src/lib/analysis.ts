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

export interface JobProgress {
  time?: number | null;
  cd?: number | null;
  force_rows?: number;
  log_bytes?: number;
  newest_time_dir?: number | null;
  tool?: string | null;
}

export interface JobEvent {
  at?: string;
  kind?: string;
  tool?: string | null;
  time?: number | null;
  cd?: number | null;
  force_rows?: number;
  log_bytes?: number;
  idle_s?: number;
  log_tail?: string;
  error?: string;
}

export interface JobTelemetry {
  status?: string;
  tool?: string | null;
  progress?: JobProgress | null;
  stalled?: boolean;
  stall_seconds?: number;
  last_progress_at?: number | null;
  log_tail?: string;
  events?: JobEvent[];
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
