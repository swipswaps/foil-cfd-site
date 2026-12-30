import * as THREE from 'three';
import type { FlowSphere } from '../data/scene';
import { backendFetch } from './backendFetch';

export interface FlowStreamline {
  points: Array<[number, number, number]>;
  speeds: number[];
}

export interface FlowFieldData {
  source?: string;
  job_id?: string;
  active_time_s?: number | null;
  u_max_m_s?: number;
  source_filename?: string | null;
  source_sha256?: string | null;
  streamlines: FlowStreamline[];
}

export const BENCHY_FLOW_URL = `${import.meta.env.BASE_URL}demo/benchy-flow-streamlines.json`;
const flowCache = new Map<string, Promise<FlowFieldData | null>>();

export function loadFlowField(url: string): Promise<FlowFieldData | null> {
  const existing = flowCache.get(url);
  if (existing) return existing;
  const pending = backendFetch(url, { cache: 'force-cache' })
    .then((res) => (res.ok ? res.json() : null))
    .then((data: FlowFieldData | null) =>
      data && Array.isArray(data.streamlines) && data.streamlines.length > 0 ? data : null,
    )
    .catch(() => null);
  flowCache.set(url, pending);
  return pending;
}

export function isStepPreviewFilename(filename?: string | null): boolean {
  return Boolean(filename && /\.(step|stp)$/i.test(filename));
}

export function isBenchyFlowModel(
  filename?: string | null,
  sphere?: FlowSphere,
): boolean {
  if (isStepPreviewFilename(filename)) return false;
  if (filename && /benchy/i.test(filename)) return true;
  if (!sphere?.halfExtents) return false;
  const dims = [
    sphere.halfExtents.x * 2,
    sphere.halfExtents.y * 2,
    sphere.halfExtents.z * 2,
  ].sort((a, b) => b - a);
  if (dims[0] <= 0) return false;
  const r1 = dims[1] / dims[0];
  const r2 = dims[2] / dims[0];
  return Math.abs(r1 - 0.8) < 0.035 && Math.abs(r2 - 0.5167) < 0.035;
}

interface PotentialOptions {
  mode: 'planar' | 'volume';
  flowSphere?: FlowSphere;
  wind: THREE.Vector3;
}

interface Obb {
  hx: number;
  hy: number;
  hz: number;
}

function clamp(value: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, value));
}

function potentialVelocity(
  x: number,
  y: number,
  z: number,
  mode: 'planar' | 'volume',
  wind: THREE.Vector3,
  U: number,
  gamma: number,
  obb: Obb | null,
): [number, number, number] {
  if (mode === 'planar') {
    let ux = wind.x;
    let uy = wind.y;
    const uz = wind.z;

    if (x > -1.12 && x < 1.12) {
      const env = Math.max(0, 1 - (x * x) / 1.2544);
      const thickness = 0.34;
      if (Math.abs(y) < thickness) {
        const side = y < 0 ? -1 : 1;
        const offSurface = 1 - Math.abs(y) / thickness;
        uy += side * U * 0.95 * env * Math.sqrt(Math.max(offSurface, 0.02));
        ux *= 0.72 + 0.28 * Math.min(1, Math.abs(y) / thickness);
      }
    }

    const dxV = x + 0.5;
    const dyV = y;
    const rV2 = dxV * dxV + dyV * dyV + 0.15;
    const decay = x > 0.5 ? Math.exp(-(x - 0.5) / 0.6) : 1;
    let uV = (-gamma / (2 * Math.PI)) * dyV / rV2 * decay;
    let vV = (gamma / (2 * Math.PI)) * dxV / rV2 * decay;
    const magV = uV * uV + vV * vV;
    const maxV = U * 2.2;
    if (magV > maxV * maxV) {
      const scale = maxV / Math.sqrt(magV);
      uV *= scale;
      vV *= scale;
    }
    return [ux + uV, uy + vV, uz];
  }

  if (!obb) return [wind.x, wind.y, wind.z];
  const ox = Math.max(Math.abs(x) - obb.hx * 0.82, 0);
  const oy = Math.max(Math.abs(y) - obb.hy * 0.82, 0);
  const oz = Math.max(Math.abs(z) - obb.hz * 0.82, 0);
  const od = Math.sqrt(ox * ox + oy * oy + oz * oz);
  if (od >= 0.52) return [wind.x, wind.y, wind.z];

  let nx = 0;
  let ny = 0;
  let nz = 0;
  if (od > 1e-5) {
    nx = Math.sign(x || 1) * ox / od;
    ny = Math.sign(y || 1) * oy / od;
    nz = Math.sign(z || 1) * oz / od;
  } else {
    const px = obb.hx - Math.abs(x);
    const py = obb.hy - Math.abs(y);
    const pz = obb.hz - Math.abs(z);
    if (px <= py && px <= pz) nx = Math.sign(x || 1);
    else if (py <= pz) ny = Math.sign(y || 1);
    else nz = Math.sign(z || 1);
  }
  const push = U * 2.9 * Math.pow(1 - od / 0.52, 1.8);
  return [wind.x + nx * push, wind.y + ny * push, wind.z + nz * push];
}

function tracePotentialLine(
  seed: [number, number, number],
  mode: 'planar' | 'volume',
  wind: THREE.Vector3,
  U: number,
  gamma: number,
  obb: Obb | null,
): FlowStreamline | null {
  const x = new THREE.Vector3(seed[0], seed[1], seed[2]);
  const v1 = new THREE.Vector3();
  const v2 = new THREE.Vector3();
  const mid = new THREE.Vector3();
  const step = mode === 'planar' ? 0.045 : 0.055;
  const steps = mode === 'planar' ? 210 : 170;
  const points: Array<[number, number, number]> = [];
  const speeds: number[] = [];

  for (let i = 0; i <= steps; i += 1) {
    const a = potentialVelocity(x.x, x.y, x.z, mode, wind, U, gamma, obb);
    v1.set(a[0], a[1], a[2]);
    mid.copy(x).addScaledVector(v1, step * 0.5);
    const b = potentialVelocity(mid.x, mid.y, mid.z, mode, wind, U, gamma, obb);
    v2.set(b[0], b[1], b[2]);
    x.addScaledVector(v2, step);

    if (i % 2 === 0) {
      points.push([x.x, x.y, x.z]);
      speeds.push(clamp(v2.length() / U, 0.2, 2.4));
    }
    if (Math.abs(x.x) > 5.2 || Math.abs(x.y) > 3.2 || Math.abs(x.z) > 3.2) break;
  }
  if (points.length < 4) return null;
  return { points, speeds };
}

export function buildPotentialStreamlines(opts: PotentialOptions): FlowStreamline[] {
  const wind = opts.wind.clone();
  const U = Math.max(wind.length(), 1e-6);
  wind.normalize();
  const alpha = Math.atan2(wind.y, wind.x);
  const gamma = Math.PI * U * 2.0 * Math.sin(alpha);
  const sphere = opts.flowSphere;
  const obb = sphere?.halfExtents
    ? {
        hx: Math.max(sphere.halfExtents.x, 0.25),
        hy: Math.max(sphere.halfExtents.y, 0.25),
        hz: Math.max(sphere.halfExtents.z, 0.25),
      }
    : null;

  const paths: FlowStreamline[] = [];
  if (opts.mode === 'planar') {
    for (const z of [-0.45, 0, 0.45]) {
      for (let i = 0; i < 10; i += 1) {
        const y = -1.7 + (3.4 * (i + 0.5)) / 10;
        const path = tracePotentialLine([-4.7, y, z], 'planar', wind, U, gamma, obb);
        if (path) paths.push(path);
      }
    }
    return paths;
  }

  const yCount = 5;
  const zCount = 5;
  for (let iy = 0; iy < yCount; iy += 1) {
    const y = -1.8 + (3.6 * iy) / (yCount - 1);
    for (let iz = 0; iz < zCount; iz += 1) {
      const z = -1.8 + (3.6 * iz) / (zCount - 1);
      const path = tracePotentialLine([-4.4, y, z], 'volume', wind, U, gamma, obb);
      if (path) paths.push(path);
    }
  }
  return paths;
}
