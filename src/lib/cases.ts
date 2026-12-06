import { backendFetch } from './backendFetch';
import type { GeometryKind, Provenance } from './aeroCase';

/** Mirrors backend/case_catalog.py. */
export interface CaseInfo {
  case_id: string;
  label: string;
  kind: GeometryKind;
  mesh: string;
  solver: string;
  external_aero: boolean;
  verified: boolean;
  reference_area_basis: string;
  reference_area_m2?: number;
  free_stream_speed_ms?: number;
  fluid_density_kg_m3?: number;
  drag_axis?: string;
  lift_axis?: string;
  note: string;
  /** Validation-only benchmark; hidden from the app selector. */
  benchmark?: boolean;
  target_cd?: number;
}

export function fetchCases(backendOrigin: string): Promise<CaseInfo[]> {
  const base = backendOrigin.replace(/\/+$/, '');
  return backendFetch(`${base}/api/cases`).then(async (res) => {
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const body = (await res.json()) as { cases?: CaseInfo[] };
    return Array.isArray(body.cases) ? body.cases : [];
  });
}

/**
 * A case is only `solver` provenance once it has been verified on an OpenFOAM
 * host. An unverified external-aero template is `screening` until then.
 */
export function caseProvenance(info: CaseInfo): Provenance {
  return info.verified ? 'solver' : 'screening';
}

/** Short badge text the UI can show without implying code compliance. */
export function caseBadge(info: CaseInfo): string {
  if (!info.verified) return 'Screening · case not yet verified';
  if (!info.external_aero) return 'Solver · channel flow (not external aero)';
  return 'Solver · external aero';
}
