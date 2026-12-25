/**
 * CFD wind-field loader and trilinear sampler.
 *
 * This is a TypeScript port of the schema and interpolation idea in
 * swipswaps/parachute-cfd-game, godot_project/scripts/wind_field.gd:
 *   https://github.com/swipswaps/parachute-cfd-game
 *
 * The GDScript file says:
 *   "Loads CFD wind field JSON and provides interpolation for game objects"
 *   "Trilinear interpolation for 3D scalar/vector fields"
 *   "Bourke, P. (1999). 'Interpolation methods'. Swinburne University."
 *
 * The JSON shape is the same one the repository's pipeline exports:
 *   metadata.grid_spacing
 *   metadata.dimensions = [nx, ny, nz]
 *   metadata.bounds = { x: [min,max], y: [min,max], z: [min,max] }
 *   velocities = [{ pos: [x,y,z], vel: [u,v,w] }, ...]
 *
 * The flat velocity index is k * ny * nx + j * nx + i, matching the GDScript
 * loader. Out-of-bounds samples clamp to the nearest grid cell rather than
 * extrapolating; the source file treats extrapolation as unreliable.
 */

export interface WindFieldBounds {
  x: [number, number];
  y: [number, number];
  z: [number, number];
}

export interface WindFieldMetadata {
  grid_spacing: number;
  dimensions: [number, number, number];
  bounds: WindFieldBounds;
  source_case?: string;
  time_step?: string;
}

export interface WindSample {
  pos: [number, number, number];
  vel: [number, number, number];
}

export interface WindField {
  metadata: WindFieldMetadata;
  velocities: WindSample[];
}

export interface WindPlanSample extends WindSample {
  speed: number;
}

function finite(value: unknown, label: string): number {
  const number = Number(value);
  if (!Number.isFinite(number)) throw new Error(`Wind field ${label} is not finite`);
  return number;
}

function pair(value: unknown, label: string): [number, number] {
  if (!Array.isArray(value) || value.length < 2) {
    throw new Error(`Wind field ${label} must be a two-number array`);
  }
  return [finite(value[0], label), finite(value[1], label)];
}

function triple(value: unknown, label: string): [number, number, number] {
  if (!Array.isArray(value) || value.length < 3) {
    throw new Error(`Wind field ${label} must be a three-number array`);
  }
  return [finite(value[0], label), finite(value[1], label), finite(value[2], label)];
}

/** Validate and normalize a wind_field.json payload. */
export function parseWindField(raw: unknown): WindField {
  if (!raw || typeof raw !== 'object') throw new Error('Wind field must be an object');
  const source = raw as Record<string, unknown>;
  const metadata = source.metadata as Record<string, unknown> | undefined;
  if (!metadata) throw new Error('Wind field metadata is missing');
  const dimensions = metadata.dimensions;
  if (!Array.isArray(dimensions) || dimensions.length < 3) {
    throw new Error('Wind field metadata.dimensions must be [nx, ny, nz]');
  }
  const bounds = metadata.bounds as Record<string, unknown> | undefined;
  if (!bounds) throw new Error('Wind field metadata.bounds is missing');
  const velocitiesRaw = source.velocities;
  if (!Array.isArray(velocitiesRaw) || velocitiesRaw.length === 0) {
    throw new Error('Wind field velocities are empty');
  }
  if (velocitiesRaw.length > 250_000) {
    throw new Error('Wind field has too many samples (max 250,000).');
  }
  const velocities: WindSample[] = velocitiesRaw.map((entry, index) => {
    const sample = entry as Record<string, unknown>;
    return {
      pos: triple(sample.pos, `velocities[${index}].pos`),
      vel: triple(sample.vel, `velocities[${index}].vel`),
    };
  });
  const nx = Math.max(2, Math.floor(finite(dimensions[0], 'dimensions[0]')));
  const ny = Math.max(2, Math.floor(finite(dimensions[1], 'dimensions[1]')));
  const nz = Math.max(1, Math.floor(finite(dimensions[2], 'dimensions[2]')));
  if (velocities.length !== nx * ny * nz) {
    throw new Error(`Wind field has ${velocities.length} samples; expected ${nx * ny * nz}`);
  }
  return {
    metadata: {
      grid_spacing: Math.max(0.0001, finite(metadata.grid_spacing, 'grid_spacing')),
      dimensions: [nx, ny, nz],
      bounds: {
        x: pair(bounds.x, 'bounds.x'),
        y: pair(bounds.y, 'bounds.y'),
        z: pair(bounds.z, 'bounds.z'),
      },
      source_case: typeof metadata.source_case === 'string' ? metadata.source_case : undefined,
      time_step: typeof metadata.time_step === 'string' ? metadata.time_step : undefined,
    },
    velocities,
  };
}

function speedOf(vel: [number, number, number]): number {
  return Math.hypot(vel[0], vel[1], vel[2]);
}

/**
 * Trilinear interpolation, with clamping at the bounds.
 *
 * For nz === 1 the field is a single horizontal slice; the k index is pinned
 * to zero and the z weight is zero. The GDScript version assumes at least two
 * cells in every axis, so this port keeps the same schema but handles the
 * common 2D export.
 */
export function sampleWindField(field: WindField, x: number, y: number, z: number): [number, number, number] {
  const { dimensions, bounds, grid_spacing } = field.metadata;
  const [nx, ny, nz] = dimensions;
  const cx = Math.min(bounds.x[1], Math.max(bounds.x[0], x));
  const cy = Math.min(bounds.y[1], Math.max(bounds.y[0], y));
  const cz = Math.min(bounds.z[1], Math.max(bounds.z[0], z));
  const gx = (cx - bounds.x[0]) / grid_spacing;
  const gy = (cy - bounds.y[0]) / grid_spacing;
  const gz = nz > 1 ? (cz - bounds.z[0]) / grid_spacing : 0;
  const i0 = Math.max(0, Math.min(nx - 1, Math.floor(gx)));
  const j0 = Math.max(0, Math.min(ny - 1, Math.floor(gy)));
  const k0 = Math.max(0, Math.min(nz - 1, Math.floor(gz)));
  const i1 = Math.min(nx - 1, i0 + 1);
  const j1 = Math.min(ny - 1, j0 + 1);
  const k1 = Math.min(nz - 1, k0 + 1);
  const fx = gx - i0;
  const fy = gy - j0;
  const fz = nz > 1 ? gz - k0 : 0;
  const at = (i: number, j: number, k: number): [number, number, number] =>
    field.velocities[k * ny * nx + j * nx + i]?.vel ?? [0, 0, 0];
  const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
  const v000 = at(i0, j0, k0);
  const v001 = at(i0, j0, k1);
  const v010 = at(i0, j1, k0);
  const v011 = at(i0, j1, k1);
  const v100 = at(i1, j0, k0);
  const v101 = at(i1, j0, k1);
  const v110 = at(i1, j1, k0);
  const v111 = at(i1, j1, k1);
  const result: [number, number, number] = [0, 0, 0];
  for (let c = 0; c < 3; c += 1) {
    const v00 = lerp(v000[c], v001[c], fz);
    const v01 = lerp(v010[c], v011[c], fz);
    const v10 = lerp(v100[c], v101[c], fz);
    const v11 = lerp(v110[c], v111[c], fz);
    const v0 = lerp(v00, v01, fy);
    const v1 = lerp(v10, v11, fy);
    result[c] = lerp(v0, v1, fx);
  }
  return result;
}

/**
 * Rotor RPM from tip-speed ratio.
 *
 * lambda = omega R / U, so omega = lambda U / R and RPM = 60 omega / (2 pi).
 * lambda is an input because it depends on the rotor design. This is a
 * screening estimate; it is not a turbine performance model.
 */
export function rotorRpm(speedMs: number, radiusM: number, tipSpeedRatio = 4): number {
  if (!(radiusM > 0)) return 0;
  return (tipSpeedRatio * Math.max(0, speedMs) * 60) / (2 * Math.PI * radiusM);
}

/** Plan-view samples at the mid-z slice, downsampled to at most nx by ny. */
export function planSamples(field: WindField, nx = 9, ny = 9): WindPlanSample[] {
  const [mx, my, mz] = field.metadata.dimensions;
  const { bounds, grid_spacing } = field.metadata;
  const zw = mz > 1 ? bounds.z[0] + ((mz - 1) * grid_spacing) / 2 : bounds.z[0];
  const out: WindPlanSample[] = [];
  for (let j = 0; j < ny; j += 1) {
    for (let i = 0; i < nx; i += 1) {
      const x = bounds.x[0] + ((mx - 1) * grid_spacing * i) / Math.max(1, nx - 1);
      const y = bounds.y[0] + ((my - 1) * grid_spacing * j) / Math.max(1, ny - 1);
      const vel = sampleWindField(field, x, y, zw);
      out.push({ pos: [x, y, zw], vel, speed: speedOf(vel) });
    }
  }
  return out;
}

/**
 * Small built-in field with the same shape as the parachute export. The wake
 * is an illustrative screening pattern, not measured data; it exists so the
 * card works before a user loads a real wind_field.json.
 */
export function demoWindField(): WindField {
  const nx = 9;
  const ny = 9;
  const nz = 1;
  const velocities: WindSample[] = [];
  for (let k = 0; k < nz; k += 1) {
    for (let j = 0; j < ny; j += 1) {
      for (let i = 0; i < nx; i += 1) {
        const x = i * 10;
        const y = j * 10;
        const dx = x - 40;
        const dy = y - 40;
        const wake = Math.exp(-(dx * dx + dy * dy) / 900);
        const u = 6 - 3.2 * wake;
        const v = 1.8 * wake * (dy >= 0 ? 1 : -1);
        velocities.push({ pos: [x, y, 0], vel: [u, v, 0] });
      }
    }
  }
  return {
    metadata: {
      grid_spacing: 10,
      dimensions: [nx, ny, nz],
      bounds: { x: [0, 80], y: [0, 80], z: [0, 10] },
      source_case: 'demo-parachute-wake',
      time_step: 'screening',
    },
    velocities,
  };
}
