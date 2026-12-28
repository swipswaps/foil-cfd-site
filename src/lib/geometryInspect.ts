import { backendFetch } from './backendFetch';

export interface GeometryManifest {
  format: string;
  units: string;
  scale_to_m: number | null;
  vertices: number;
  triangles: number;
  dimensions: number[];
  dimensions_m: number[] | null;
  bounds?: { min: number[]; max: number[] };
  surface_area?: number;
  surface_area_m2?: number | null;
  signed_volume?: number;
  volume: number;
  volume_m3: number | null;
  watertight: boolean;
  boundary_edges: number;
  nonmanifold_edges: number;
  inconsistent_edges: number;
  degenerate_triangles: number;
  orientation?: 'positive' | 'negative' | 'zero';
  components?: number;
  warnings: string[];
  source: { filename: string; bytes: number; sha256: string };
}

export function inspectGeometry(
  file: File,
  backendOrigin: string,
  units = 'unknown',
): Promise<GeometryManifest> {
  const base = backendOrigin.replace(/\/+$/, '');
  const query = new URLSearchParams({ filename: file.name, units });
  return backendFetch(`${base}/api/geometry/inspect?${query}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: file,
  }).then(async (res) => {
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        /* keep the status text */
      }
      throw new Error(detail);
    }
    return (await res.json()) as GeometryManifest;
  });
}
