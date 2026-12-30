import { useEffect, useMemo, useRef, useState } from 'react';
import { useFrame } from '@react-three/fiber';
import * as THREE from 'three';
import type { FlowSphere } from '../data/scene';
import {
  BENCHY_FLOW_URL,
  buildPotentialStreamlines,
  isBenchyFlowModel,
  loadFlowField,
  type FlowFieldData,
  type FlowStreamline,
} from '../lib/flowStreamlines';

interface Props {
  flowSphere?: FlowSphere;
  bodyQuaternion?: THREE.Quaternion;
  mode?: 'planar' | 'volume';
  count?: number;
  speed?: number;
  windVector?: [number, number, number];
  filename?: string;
  flowUrl?: string;
}

const IDENTITY = new THREE.Quaternion();

interface PathMeta {
  points: Array<[number, number, number]>;
  speeds: number[];
  cumulative: number[];
  total: number;
}

function pseudo(i: number, salt: number): number {
  const x = Math.sin(i * 12.9898 + salt) * 43758.5453;
  return x - Math.floor(x);
}

function makeDotTexture(): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const gradient = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  gradient.addColorStop(0, 'rgba(255,255,255,1)');
  gradient.addColorStop(0.28, 'rgba(205,245,255,0.95)');
  gradient.addColorStop(0.62, 'rgba(80,195,255,0.35)');
  gradient.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 64, 64);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function buildPathMeta(paths: FlowStreamline[]): PathMeta[] {
  return paths.map((path) => {
    const cumulative: number[] = [0];
    for (let i = 1; i < path.points.length; i += 1) {
      const a = path.points[i - 1];
      const b = path.points[i];
      const dx = b[0] - a[0];
      const dy = b[1] - a[1];
      const dz = b[2] - a[2];
      cumulative.push(cumulative[i - 1] + Math.sqrt(dx * dx + dy * dy + dz * dz));
    }
    return {
      points: path.points,
      speeds: path.speeds,
      cumulative,
      total: cumulative[cumulative.length - 1] || 1,
    };
  });
}

function samplePath(meta: PathMeta, u: number): [number, number, number, number] {
  const target = u * meta.total;
  let lo = 0;
  let hi = meta.cumulative.length - 1;
  while (lo < hi - 1) {
    const mid = (lo + hi) >> 1;
    if (meta.cumulative[mid] <= target) lo = mid;
    else hi = mid;
  }
  const span = meta.cumulative[hi] - meta.cumulative[lo] || 1;
  const t = clamp01((target - meta.cumulative[lo]) / span);
  const a = meta.points[lo];
  const b = meta.points[hi];
  const sa = meta.speeds[lo] ?? 1;
  const sb = meta.speeds[hi] ?? sa;
  return [
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
    sa + (sb - sa) * t,
  ];
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function speedColor(t: number, out: THREE.Color): void {
  const n = clamp01(t);
  out.setHSL(0.58 - 0.42 * Math.pow(n, 0.75), 0.86, 0.56 + 0.08 * n);
}

export function FlowParticles({
  flowSphere,
  bodyQuaternion,
  mode = 'planar',
  count = 2500,
  speed = 2.0,
  windVector = [1, 0, 0],
  filename,
  flowUrl,
}: Props) {
  const solvedUrl = flowUrl || (isBenchyFlowModel(filename, flowSphere) ? BENCHY_FLOW_URL : null);
  const [loadedFlow, setLoadedFlow] = useState<{ url: string; data: FlowFieldData | null } | null>(null);
  const dotTexture = useMemo(() => makeDotTexture(), []);

  useEffect(() => {
    if (!solvedUrl) return;
    let cancelled = false;
    loadFlowField(solvedUrl).then((data) => {
      if (!cancelled) setLoadedFlow({ url: solvedUrl, data });
    });
    return () => { cancelled = true; };
  }, [solvedUrl]);

  const actualFlow = solvedUrl && loadedFlow?.url === solvedUrl ? loadedFlow.data : undefined;

  useEffect(() => () => {
    dotTexture?.dispose();
  }, [dotTexture]);

  const windLocal = useMemo(() => {
    const q = bodyQuaternion ?? IDENTITY;
    return new THREE.Vector3(windVector[0], windVector[1], windVector[2]).applyQuaternion(q.clone().invert());
  }, [bodyQuaternion, windVector]);

  const paths = useMemo<FlowStreamline[]>(() => {
    if (solvedUrl) {
      if (actualFlow === undefined) return [];
      if (actualFlow?.streamlines?.length) return actualFlow.streamlines;
    }
    return buildPotentialStreamlines({ mode, flowSphere, wind: windLocal });
  }, [solvedUrl, actualFlow, mode, flowSphere, windLocal]);

  const pathMetas = useMemo(() => buildPathMeta(paths), [paths]);

  const maxSpeed = useMemo(() => {
    let max = 0;
    for (const path of paths) {
      for (const s of path.speeds) if (s > max) max = s;
    }
    return max > 0 ? max : 1;
  }, [paths]);

  const lineGeometry = useMemo(() => {
    const positions: number[] = [];
    const colors: number[] = [];
    const color = new THREE.Color();
    for (const path of paths) {
      const { points, speeds } = path;
      for (let i = 0; i < points.length - 1; i += 1) {
        const a = points[i];
        const b = points[i + 1];
        positions.push(a[0], a[1], a[2], b[0], b[1], b[2]);
        speedColor(((speeds[i] ?? 0) + (speeds[i + 1] ?? 0)) * 0.5 / maxSpeed, color);
        colors.push(color.r, color.g, color.b, color.r, color.g, color.b);
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    geometry.computeBoundingSphere();
    return geometry;
  }, [paths, maxSpeed]);

  useEffect(() => () => { lineGeometry.dispose(); }, [lineGeometry]);

  const particleCount = Math.max(120, Math.min(count, 900));

  const particleData = useMemo(() => {
    const positions = new Float32Array(particleCount * 3);
    const colors = new Float32Array(particleCount * 3);
    const particles: Array<{ pathIndex: number; u: number; rate: number }> = [];
    const color = new THREE.Color();
    if (pathMetas.length > 0) {
      for (let i = 0; i < particleCount; i += 1) {
        const pathIndex = i % pathMetas.length;
        const u = pseudo(i, 5.3);
        const rate = 0.8 + pseudo(i, 6.7) * 1.15;
        particles.push({ pathIndex, u, rate });
        const sample = samplePath(pathMetas[pathIndex], u);
        positions[i * 3] = sample[0];
        positions[i * 3 + 1] = sample[1];
        positions[i * 3 + 2] = sample[2];
        speedColor(sample[3] / maxSpeed, color);
        colors[i * 3] = color.r;
        colors[i * 3 + 1] = color.g;
        colors[i * 3 + 2] = color.b;
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geometry.computeBoundingSphere();
    return { geometry, particles };
  }, [pathMetas, particleCount, maxSpeed]);

  useEffect(() => () => { particleData.geometry.dispose(); }, [particleData]);

  const particleStateRef = useRef<Array<{ pathIndex: number; u: number; rate: number }>>([]);
  useEffect(() => {
    particleStateRef.current = particleData.particles.map((particle) => ({ ...particle }));
  }, [particleData]);

  useFrame((_, delta) => {
    const particleStates = particleStateRef.current;
    if (pathMetas.length === 0 || particleStates.length === 0) return;
    const posAttr = particleData.geometry.getAttribute('position') as THREE.BufferAttribute;
    const colAttr = particleData.geometry.getAttribute('color') as THREE.BufferAttribute;
    const positions = posAttr.array as Float32Array;
    const colors = colAttr.array as Float32Array;
    const dt = Math.min(delta, 0.05) * Math.max(0.35, speed);
    const color = new THREE.Color();
    for (let i = 0; i < particleStates.length; i += 1) {
      const particle = particleStates[i];
      const meta = pathMetas[particle.pathIndex];
      particle.u = (particle.u + dt * particle.rate * 0.17) % 1;
      const sample = samplePath(meta, particle.u);
      positions[i * 3] = sample[0];
      positions[i * 3 + 1] = sample[1];
      positions[i * 3 + 2] = sample[2];
      speedColor(sample[3] / maxSpeed, color);
      colors[i * 3] = color.r;
      colors[i * 3 + 1] = color.g;
      colors[i * 3 + 2] = color.b;
    }
    posAttr.needsUpdate = true;
    colAttr.needsUpdate = true;
  });

  if (paths.length === 0) return null;

  return (
    <group quaternion={bodyQuaternion ?? IDENTITY}>
      <lineSegments geometry={lineGeometry} frustumCulled={false}>
        <lineBasicMaterial
          vertexColors
          transparent
          opacity={0.28}
          depthWrite={false}
        />
      </lineSegments>
      <points geometry={particleData.geometry} frustumCulled={false}>
        <pointsMaterial
          map={dotTexture ?? undefined}
          size={0.075}
          sizeAttenuation
          vertexColors
          transparent
          opacity={0.95}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </points>
    </group>
  );
}
