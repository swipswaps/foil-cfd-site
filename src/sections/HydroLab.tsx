import { useEffect, useMemo, useRef, useState, type WheelEvent } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { OrbitControls } from '../components/OrbitControls';
import * as THREE from 'three';
import { useBackendProbe } from '../hooks/useBackendProbe';
import { solverStatusLabel } from '../lib/solverStatus';
import { buildLabSearch } from '../lib/labUrl';
import { backendFetch } from '../lib/backendFetch';
import {
  INTENT_DECISIONS,
  INTENT_DELIVERABLES,
  SOLVER_CASE_FACT,
  STUDY_USE_CASES,
  assumptionsLedger,
  buildOperatingEnvelope,
  buildReportHtml,
  buildReportManifest,
  caseCompatibility,
  computeHydroMetrics,
  deduceIntent,
  downloadBlob,
  makeTradeCandidate,
  normalizeStudyBrief,
  normalizeTradeCandidates,
  requiredLiftN,
  slugify,
  specFromBrief,
  studyVerdict,
  tradeCandidatesCsv,
  tradeCandidatesHtml,
  type CpStation,
  type GciResult,
  type HydroInputs,
  type IntentDecision,
  type IntentDeliverable,
  type StudyBrief,
  type StudyUseCase,
  type TradeStudyCandidate,
} from '../lib/study';
import {
  MATERIALS,
  normalizePhysicsInputs,
  physicsScreensJson,
  screenPhysics,
  type PhysicsInputs,
  type ScreenStatus,
} from '../lib/physicsScreens';
import { GeometryGciPanel } from '../components/GeometryGciPanel';

type HydroParams = HydroInputs;

function pseudo(i: number, salt: number): number {
  const x = Math.sin(i * 12.9898 + salt) * 43758.5453;
  return x - Math.floor(x);
}

function HydrofoilAssembly({ aoaDeg, speedKnots, cavitating }: { aoaDeg: number; speedKnots: number; cavitating: boolean }) {
  const groupRef = useRef<THREE.Group>(null);
  const particlesRef = useRef<THREE.Points>(null);

  const foilGeometry = useMemo(() => {
    const shape = new THREE.Shape();
    const pts = 48;
    for (let i = 0; i <= pts; i++) {
      const t = i / pts;
      const yt = 5 * 0.12 * (0.2969 * Math.sqrt(t) - 0.126 * t - 0.3516 * t * t + 0.2843 * t * t * t - 0.1015 * t * t * t * t);
      const yc = 0.02 * Math.sin(Math.PI * t);
      const x = (t - 0.35) * 2.2;
      const y = (yc + yt) * 2.2;
      if (i === 0) shape.moveTo(x, y); else shape.lineTo(x, y);
    }
    for (let i = pts; i >= 0; i--) {
      const t = i / pts;
      const yt = 5 * 0.12 * (0.2969 * Math.sqrt(t) - 0.126 * t - 0.3516 * t * t + 0.2843 * t * t * t - 0.1015 * t * t * t * t);
      const yc = 0.02 * Math.sin(Math.PI * t);
      const x = (t - 0.35) * 2.2;
      const y = (yc - yt) * 2.2;
      shape.lineTo(x, y);
    }
    const extrude = new THREE.ExtrudeGeometry(shape, { depth: 4.6, bevelEnabled: true, bevelThickness: 0.04, bevelSize: 0.03, bevelSegments: 3 });
    extrude.translate(0, 0, -2.3);
    return extrude;
  }, []);

  const particlePositions = useMemo(() => {
    const count = 420;
    const arr = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      arr[i * 3] = (pseudo(i, 1.0) - 0.5) * 12;
      arr[i * 3 + 1] = (pseudo(i, 2.0) - 0.5) * 4.5;
      arr[i * 3 + 2] = (pseudo(i, 3.0) - 0.5) * 5.2;
    }
    return arr;
  }, []);

  useFrame((_, delta) => {
    if (groupRef.current) {
      const targetRot = (-aoaDeg * Math.PI) / 180;
      groupRef.current.rotation.z = THREE.MathUtils.lerp(groupRef.current.rotation.z, targetRot, 0.14);
    }
    if (particlesRef.current) {
      const pos = particlesRef.current.geometry.attributes.position as THREE.BufferAttribute;
      const vx = Math.max(0.8, speedKnots * 0.22);
      for (let i = 0; i < pos.count; i++) {
        let x = pos.getX(i) + vx * delta;
        if (x > 6) x = -6;
        pos.setX(i, x);
      }
      pos.needsUpdate = true;
    }
  });

  return (
    <>
      <ambientLight intensity={0.65} />
      <directionalLight position={[5, 8, 6]} intensity={1.35} color="#BAE6FD" />
      <pointLight position={[-4, -3, -4]} intensity={0.6} color="#0284C7" />
      <mesh position={[0, 1.85, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[14, 9]} />
        <meshStandardMaterial color="#0EA5E9" transparent opacity={0.14} side={THREE.DoubleSide} />
      </mesh>
      <group ref={groupRef}>
        <mesh geometry={foilGeometry}>
          <meshStandardMaterial color={cavitating ? '#F97316' : '#38BDF8'} metalness={0.55} roughness={0.25} />
        </mesh>
        <mesh position={[0.15, 0.95, 0]}>
          <boxGeometry args={[0.55, 1.85, 0.09]} />
          <meshStandardMaterial color="#0F2942" metalness={0.7} roughness={0.3} />
        </mesh>
      </group>
      <points ref={particlesRef}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[particlePositions, 3]} />
        </bufferGeometry>
        <pointsMaterial size={0.055} color={cavitating ? '#FDBA74' : '#7DD3FC'} transparent opacity={0.78} />
      </points>
      <OrbitControls enablePan={false} minDistance={4.2} maxDistance={13} />
    </>
  );
}

function CpCavitationChart({ stations, sigma, cavitating }: { stations: CpStation[]; sigma: number; cavitating: boolean }) {
  const w = 540; const h = 230; const padL = 46; const padR = 16; const padT = 30; const padB = 30;
  const innerW = w - padL - padR; const innerH = h - padT - padB;
  const minCp = Math.min(-3.0, -sigma - 0.4, ...stations.map((s) => s.cpUpper));
  const maxCp = 1.2;
  const mapX = (xc: number) => padL + xc * innerW;
  const mapY = (cp: number) => padT + ((cp - minCp) / (maxCp - minCp)) * innerH;
  const upperPath = stations.map((s, i) => `${i === 0 ? 'M' : 'L'} ${mapX(s.xc).toFixed(1)} ${mapY(s.cpUpper).toFixed(1)}`).join(' ');
  const lowerPath = stations.map((s, i) => `${i === 0 ? 'M' : 'L'} ${mapX(s.xc).toFixed(1)} ${mapY(s.cpLower).toFixed(1)}`).join(' ');
  const cavY = mapY(-sigma);

  return (
    <svg viewBox={`0 0 ${w} ${h}`} style={{ width: '100%', height: 'auto', display: 'block' }}>
      <rect x={0} y={0} width={w} height={h} rx={8} fill="#07192B" />
      <line x1={padL + 4} y1={14} x2={padL + 22} y2={14} stroke={cavitating ? '#F97316' : '#FACC15'} strokeWidth={1.6} strokeDasharray="5 4" />
      <text x={padL + 28} y={18} fill={cavitating ? '#FB923C' : '#FACC15'} fontSize="12">Cavitation limit (-σ = -{sigma.toFixed(2)})</text>
      {cavY > padT && <rect x={padL} y={padT} width={innerW} height={Math.min(innerH, Math.max(0, cavY - padT))} fill="rgba(249, 115, 22, 0.14)" />}
      <line x1={padL} y1={mapY(0)} x2={w - padR} y2={mapY(0)} stroke="#1E3A5F" strokeDasharray="3 3" />
      {cavY >= padT && cavY <= h - padB && (
        <line x1={padL} y1={cavY} x2={w - padR} y2={cavY} stroke={cavitating ? '#F97316' : '#FACC15'} strokeWidth={1.6} strokeDasharray="5 4" />
      )}
      <path d={upperPath} fill="none" stroke="#38BDF8" strokeWidth={2.4} />
      <path d={lowerPath} fill="none" stroke="#34D399" strokeWidth={2} />
      <text x={padL} y={h - 8} fill="#7FB6D4" fontSize="12">Leading Edge (x/c = 0)</text>
      <text x={w - padR - 108} y={h - 8} fill="#7FB6D4" fontSize="12">Trailing Edge (1.0)</text>
      <text x={8} y={padT + 10} fill="#7FB6D4" fontSize="12">-Cp</text>
    </svg>
  );
}

const STUDY_STEPS = ['Mission', 'Geometry', 'Envelope', 'Solver & report'] as const;
const BADGE_COLORS = {
  pass: { bg: 'rgba(16,185,129,0.14)', border: '#059669', fg: '#6EE7B7' },
  caution: { bg: 'rgba(250,204,21,0.14)', border: '#CA8A04', fg: '#FDE047' },
  fail: { bg: 'rgba(249,115,22,0.16)', border: '#EA580C', fg: '#FDBA74' },
};

function StudyNumberField({ label, value, min, max, step, unit, onChange }: {
  label: string; value: number; min: number; max: number; step: number; unit: string;
  onChange: (value: number) => void;
}) {
  return (
    <label style={{ display: 'grid', gap: '0.3rem', fontSize: '0.82rem', color: '#B8D8E6' }}>
      <span>{label}</span>
      <span style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
        <input
          type="number"
          value={value}
          min={min}
          max={max}
          step={step}
          onChange={(e) => {
            const n = Number(e.target.value);
            if (Number.isFinite(n)) onChange(Math.min(max, Math.max(min, n)));
          }}
          style={{ width: '100%', background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }}
        />
        <span style={{ color: '#7FB6D4', minWidth: '3.2rem' }}>{unit}</span>
      </span>
    </label>
  );
}

export function HydroApp() {
  const [brief, setBrief] = useState<StudyBrief>(() => {
    try {
      const raw = window.localStorage.getItem('foil.studyBrief');
      if (raw) return normalizeStudyBrief(JSON.parse(raw));
    } catch {
      return { ...STUDY_USE_CASES['e-foil'] };
    }
    return { ...STUDY_USE_CASES['e-foil'] };
  });
  const [step, setStep] = useState(0);
  const [copied, setCopied] = useState(false);
  const [candidateName, setCandidateName] = useState('Design 1');
  const [tradeCandidates, setTradeCandidates] = useState<TradeStudyCandidate[]>(() => {
    try {
      const raw = window.localStorage.getItem('foil.tradeStudy');
      return raw ? normalizeTradeCandidates(JSON.parse(raw)) : [];
    } catch {
      return [];
    }
  });
  const [gciResult, setGciResult] = useState<GciResult | null>(() => {
    try {
      const raw = window.localStorage.getItem('foil.gciResult');
      return raw ? JSON.parse(raw) as GciResult : null;
    } catch {
      return null;
    }
  });
  const [gciLoading, setGciLoading] = useState(false);
  const [gciError, setGciError] = useState<string | null>(null);
  const [physicsInputs, setPhysicsInputs] = useState<PhysicsInputs>(() => {
    try {
      const raw = window.localStorage.getItem('foil.physicsInputs');
      return raw ? normalizePhysicsInputs(JSON.parse(raw)) : normalizePhysicsInputs(null);
    } catch {
      return normalizePhysicsInputs(null);
    }
  });
  const backend = useBackendProbe();

  useEffect(() => {
    try { window.localStorage.setItem('foil.studyBrief', JSON.stringify(brief)); } catch { return; }
  }, [brief]);

  useEffect(() => {
    try { window.localStorage.setItem('foil.tradeStudy', JSON.stringify(tradeCandidates)); } catch { return; }
  }, [tradeCandidates]);

  useEffect(() => {
    try { window.localStorage.setItem('foil.physicsInputs', JSON.stringify(physicsInputs)); } catch { return; }
  }, [physicsInputs]);

  const params: HydroParams = useMemo(() => ({
    speedKnots: (brief.speedKnotsMin + brief.speedKnotsMax) / 2,
    aoaDeg: brief.aoaDeg,
    depthMeters: brief.depthMeters,
    spanMeters: brief.spanMeters,
    chordMeters: brief.chordMeters,
    waterTempC: brief.waterTempC,
    salinityPsu: brief.salinityPsu,
  }), [brief]);

  const m = useMemo(() => computeHydroMetrics(params), [params]);
  const envelope = useMemo(() => buildOperatingEnvelope(brief), [brief]);
  const compatibility = useMemo(() => caseCompatibility(brief), [brief]);
  const verdict = useMemo(() => studyVerdict(brief, envelope, compatibility), [brief, envelope, compatibility]);
  const deduced = useMemo(() => deduceIntent(brief), [brief]);
  const targetLift = requiredLiftN(brief);
  const badge = BADGE_COLORS[verdict.level];
  const studySearch = buildLabSearch({
    useCase: brief.useCase,
    mass: brief.craftMassKg,
    sMin: brief.speedKnotsMin,
    sMax: brief.speedKnotsMax,
    depth: brief.depthMeters,
    temp: brief.waterTempC,
    salinity: brief.salinityPsu,
    span: brief.spanMeters,
    chord: brief.chordMeters,
    aoa: brief.aoaDeg,
    decision: brief.intentDecision,
    deliverable: brief.intentDeliverable,
  });
  const labHref = `./index.html${studySearch}#cfd`;
  const fileBase = `foil-${slugify(brief.label)}`;
  const gciSpec = useMemo(() => specFromBrief(brief, 200), [brief]);
  const gciMatches = Boolean(gciResult?.geometry && (
    ['span_m', 'chord_m', 'aoa_deg', 'speed_ms', 'depth_m', 'water_temp_c', 'salinity_psu'] as const
  ).every((key) => {
    const a = gciResult?.geometry?.[key];
    const b = gciSpec[key];
    return typeof a === 'number' && Math.abs(a - b) <= Math.max(0.01, Math.abs(b) * 0.01);
  }));
  const cdGci = gciResult?.gci?.cd;
  const clGci = gciResult?.gci?.cl;
  const gciMaxYPlus = Math.max(0, ...(gciResult?.levels ?? []).map((level) => level.y_plus?.body_avg ?? 0));
  const gciMaxYPlusLocal = Math.max(0, ...(gciResult?.levels ?? []).map((level) => level.y_plus?.body_max ?? 0));
  const candidateCount = tradeCandidates.length;
  const bestLdOverall = tradeCandidates.length
    ? Math.max(...tradeCandidates.map((c) => c.metrics.bestLd))
    : 0;
  const bestSafeOverall = tradeCandidates.reduce<number | null>((best, c) => {
    const v = c.metrics.maxSafeKnots;
    return v !== null && (best === null || v > best) ? v : best;
  }, null);
  const lowestGciOverall = tradeCandidates.reduce<number | null>((best, c) => {
    const v = c.metrics.gciCdPercent;
    return v !== null && (best === null || v < best) ? v : best;
  }, null);
  const physics = useMemo(() => screenPhysics(brief, m, physicsInputs), [brief, m, physicsInputs]);
  const screenStyle: Record<ScreenStatus, { bg: string; border: string; fg: string }> = {
    clear: { bg: 'rgba(16,185,129,0.14)', border: '#059669', fg: '#6EE7B7' },
    pass: { bg: 'rgba(16,185,129,0.14)', border: '#059669', fg: '#6EE7B7' },
    caution: { bg: 'rgba(250,204,21,0.14)', border: '#CA8A04', fg: '#FDE047' },
    risk: { bg: 'rgba(249,115,22,0.16)', border: '#EA580C', fg: '#FDBA74' },
    fail: { bg: 'rgba(249,115,22,0.16)', border: '#EA580C', fg: '#FDBA74' },
    inception: { bg: 'rgba(249,115,22,0.16)', border: '#EA580C', fg: '#FDBA74' },
  };
  const badgeFor = (status: ScreenStatus) => (
    <span style={{ display: 'inline-block', padding: '0.18rem 0.6rem', borderRadius: '999px', border: `1px solid ${screenStyle[status].border}`, background: screenStyle[status].bg, color: screenStyle[status].fg, fontSize: '0.72rem', fontWeight: 700 }}>
      {status.toUpperCase()}
    </span>
  );
  const screenCard = (title: string, status: ScreenStatus, metrics: string[], note: string) => (
    <div style={{ background: '#061320', border: '1px solid #16324F', borderRadius: '8px', padding: '0.8rem', display: 'grid', gap: '0.45rem', alignContent: 'start' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.4rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.9rem', color: '#7DD3FC' }}>{title}</h3>
        {badgeFor(status)}
      </div>
      <div style={{ display: 'grid', gap: '0.2rem', fontSize: '0.8rem', color: '#E2F4FF' }}>
        {metrics.map((line) => <span key={line}>{line}</span>)}
      </div>
      <p style={{ margin: 0, fontSize: '0.78rem', color: '#B8D8E6' }}>{note}</p>
    </div>
  );

  const saveCandidate = () => {
    const candidate = makeTradeCandidate(brief, candidateName || brief.label, gciMatches ? gciResult : null);
    setTradeCandidates((prev) => [...prev, candidate].slice(-8));
    setCandidateName(`Design ${Math.min(8, tradeCandidates.length + 2)}`);
  };

  const loadCandidate = (candidate: TradeStudyCandidate) => {
    setBrief(normalizeStudyBrief(candidate.brief));
    setGciResult(null);
    setGciError(null);
    setStep(0);
  };

  const runGci = async (mode: 'snappy3d' | 'structured2d' | 'structuredX3d' = 'snappy3d') => {
    if (!backend.backendOrigin) {
      setGciError('Connect a local or remote backend before running a GCI study.');
      return;
    }
    setGciLoading(true);
    setGciError(null);
    try {
      const res = await backendFetch(`${backend.backendOrigin}/api/hydrofoil/gci`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...gciSpec,
          mode,
          iterations: mode === 'structured2d' ? 1200 : gciSpec.iterations,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setGciResult(data as GciResult);
      try { window.localStorage.setItem('foil.gciResult', JSON.stringify(data)); } catch { setGciError('GCI result could not be saved locally.'); }
    } catch (err) {
      setGciError(err instanceof Error ? err.message : 'GCI study failed.');
    } finally {
      setGciLoading(false);
    }
  };

  const copyLink = async () => {
    const url = new URL(labHref, window.location.href).toString();
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const onWheelCapture = (e: WheelEvent<HTMLDivElement>) => {
    if (!e.ctrlKey && !e.metaKey) e.stopPropagation();
  };

  const applyTemplate = (useCase: StudyUseCase) => setBrief({ ...STUDY_USE_CASES[useCase] });
  const stepIndex = deduced.nextStep === 'solver' ? 3 : 2;

  return (
    <div className="hydro-shell" style={{ fontFamily: 'Inter, system-ui, sans-serif', minHeight: '100vh', background: '#061320', color: '#E2F4FF' }}>
      <header style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', padding: '1rem 1.75rem', borderBottom: '1px solid #16324F', background: '#081829', gap: '1rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
          <strong style={{ fontSize: '1.15rem', letterSpacing: '0.04em', color: '#38BDF8' }}>HYDRO.FOIL.CFD</strong>
          <span className="hydro-descriptor" style={{ fontSize: '0.75rem', padding: '0.2rem 0.55rem', borderRadius: '999px', background: '#0F2942', color: '#7DD3FC' }}>Marine · e-Foil · AUV Hydrodynamics</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', fontSize: '0.85rem' }}>
          <a href="./index.html" style={{ color: '#93C5FD', textDecoration: 'none' }}>← Core FOIL.CFD Hub</a>
          <button
            type="button"
            onClick={backend.probe}
            title={backend.status === 'offline' ? backend.reason : undefined}
            style={{ padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.78rem', font: 'inherit', cursor: backend.status === 'online' ? 'default' : 'pointer', background: backend.status === 'online' ? 'rgba(16,185,129,0.16)' : 'rgba(148,163,184,0.14)', color: backend.status === 'online' ? '#34D399' : '#94A3B8', border: `1px solid ${backend.status === 'online' ? '#059669' : '#334155'}` }}
          >
            {solverStatusLabel(backend.status, backend.solverAvailable, 'node')}
          </button>
        </div>
      </header>
      <main style={{ maxWidth: '1240px', margin: '0 auto', padding: '2rem 1.5rem 4rem' }}>
        <section style={{ marginBottom: '2rem' }}>
          <h1 style={{ fontSize: 'clamp(1.55rem, 5vw, 2.1rem)', margin: '0 0 0.6rem', color: '#F0F9FF' }}>Cavitation-Safe Hydrofoil &amp; Subsea Wing Engineering</h1>
          <p style={{ maxWidth: '780px', color: '#94C3DF', lineHeight: 1.6, margin: '0 0 1.25rem' }}>
            Screen e-foil wings, America&apos;s Cup T-foils, and AUV hydroplanes before cutting carbon or CNC tooling. Inspect 3D flow geometry, lift-to-drag estimates, and cavitation inception margins in your browser. This page is a screening preview; the local OpenFOAM live solver runs the bundled 3D NACA 0012 hydrofoil case (1 m chord, 2 m span, 4° pitch) in seawater, while the sliders remain a fast estimate.
          </p>
          <details style={{ maxWidth: '780px', margin: '0 0 1.25rem', background: '#081A2C', border: '1px solid #16324F', borderRadius: '8px', padding: '0.75rem 1rem', color: '#B8D8E6', fontSize: '0.88rem', lineHeight: 1.6 }}>
            <summary style={{ cursor: 'pointer', color: '#38BDF8', fontWeight: 600 }}>How to use this page</summary>
            <ol style={{ margin: '0.6rem 0 0 1.1rem', padding: 0 }}>
              <li>Start from a preset or choose a study template below, then set mission and geometry constraints.</li>
              <li>Read the cavitation badge first: green is cavitation-free with a margin, orange means inception. Reduce speed or angle, or increase depth, to recover margin.</li>
              <li>Use the tiles for lift (N and kgf), drag with L/D, cavitation number σ, peak suction, Reynolds number, and the Cp chart against the cavitation limit.</li>
              <li>Work through the four-step design study below to export an operating envelope, a shareable link, a JSON manifest, and a self-contained HTML screening report before opening the 3D Lab solver.</li>
            </ol>
          </details>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem' }}>
            <button onClick={() => applyTemplate('e-foil')} style={{ background: brief.useCase === 'e-foil' ? '#0EA5E9' : '#0F2942', color: brief.useCase === 'e-foil' ? '#04101D' : '#E0F2FE', border: '1px solid #1E4976', padding: '0.45rem 0.9rem', borderRadius: '6px', cursor: 'pointer', fontWeight: brief.useCase === 'e-foil' ? 600 : 400 }}>Preset: e-Foil Cruiser (20 kt)</button>
            <button onClick={() => applyTemplate('racing')} style={{ background: brief.useCase === 'racing' ? '#0EA5E9' : '#0F2942', color: brief.useCase === 'racing' ? '#04101D' : '#E0F2FE', border: '1px solid #1E4976', padding: '0.45rem 0.9rem', borderRadius: '6px', cursor: 'pointer', fontWeight: brief.useCase === 'racing' ? 600 : 400 }}>Preset: High-Speed Racing T-Foil (38 kt)</button>
            <button onClick={() => applyTemplate('auv')} style={{ background: brief.useCase === 'auv' ? '#0EA5E9' : '#0F2942', color: brief.useCase === 'auv' ? '#04101D' : '#E0F2FE', border: '1px solid #1E4976', padding: '0.45rem 0.9rem', borderRadius: '6px', cursor: 'pointer', fontWeight: brief.useCase === 'auv' ? 600 : 400 }}>Preset: Subsea AUV Hydroplane (15 m depth)</button>
          </div>
        </section>
        <section className="hydro-intent-guide" aria-labelledby="hydro-intent-title" style={{ background: '#081A2C', border: '1px solid #1E4976', borderRadius: '10px', padding: '1.25rem', marginBottom: '1.5rem' }}>
          <div style={{ marginBottom: '0.9rem' }}>
            <h2 id="hydro-intent-title" style={{ fontSize: '1.25rem', margin: 0, color: '#F0F9FF' }}>Intent guide: clarify before you compute</h2>
            <p style={{ margin: '0.25rem 0 0', fontSize: '0.84rem', color: '#7FB6D4' }}>Three multiple-choice answers deduce your template, the decision the study must settle, and the next deliverable. Change any answer to re-deduce.</p>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '0.9rem' }}>
            <fieldset style={{ margin: 0, padding: '0.65rem 0.75rem', border: '1px solid #16324F', borderRadius: '8px' }}>
              <legend style={{ padding: '0 0.3rem', color: '#7DD3FC', fontWeight: 600, fontSize: '0.82rem' }}>1. What are you designing?</legend>
              {(['e-foil', 'racing', 'auv'] as StudyUseCase[]).map((option) => {
                const template = STUDY_USE_CASES[option];
                return (
                  <label key={option} style={{ display: 'flex', alignItems: 'flex-start', gap: '0.45rem', marginBottom: '0.45rem', fontSize: '0.82rem', color: '#CBD5E1', cursor: 'pointer' }}>
                    <input type="radio" name="hydro-intent-design" checked={brief.useCase === option} onChange={() => applyTemplate(option)} style={{ marginTop: '0.15rem', accentColor: '#0EA5E9' }} />
                    <span>
                      <strong style={{ color: '#E0F2FE' }}>{template.label}</strong>
                      <span style={{ display: 'block', color: '#7FB6D4', fontSize: '0.75rem' }}>{template.spanMeters} m span · {template.chordMeters} m chord · {((template.speedKnotsMin + template.speedKnotsMax) / 2).toFixed(0)} kt · {template.depthMeters} m depth</span>
                    </span>
                  </label>
                );
              })}
            </fieldset>
            <fieldset style={{ margin: 0, padding: '0.65rem 0.75rem', border: '1px solid #16324F', borderRadius: '8px' }}>
              <legend style={{ padding: '0 0.3rem', color: '#7DD3FC', fontWeight: 600, fontSize: '0.82rem' }}>2. What decision must this study settle?</legend>
              {INTENT_DECISIONS.map((option) => (
                <label key={option.id} style={{ display: 'flex', alignItems: 'flex-start', gap: '0.45rem', marginBottom: '0.45rem', fontSize: '0.82rem', color: '#CBD5E1', cursor: 'pointer' }}>
                  <input type="radio" name="hydro-intent-decision" checked={brief.intentDecision === option.id} onChange={() => setBrief({ ...brief, intentDecision: option.id as IntentDecision })} style={{ marginTop: '0.15rem', accentColor: '#0EA5E9' }} />
                  <span>
                    <strong style={{ color: '#E0F2FE' }}>{option.label}</strong>
                    <span style={{ display: 'block', color: '#7FB6D4', fontSize: '0.75rem' }}>{option.detail}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            <fieldset style={{ margin: 0, padding: '0.65rem 0.75rem', border: '1px solid #16324F', borderRadius: '8px' }}>
              <legend style={{ padding: '0 0.3rem', color: '#7DD3FC', fontWeight: 600, fontSize: '0.82rem' }}>3. What deliverable do you need?</legend>
              {INTENT_DELIVERABLES.map((option) => (
                <label key={option.id} style={{ display: 'flex', alignItems: 'flex-start', gap: '0.45rem', marginBottom: '0.45rem', fontSize: '0.82rem', color: '#CBD5E1', cursor: 'pointer' }}>
                  <input type="radio" name="hydro-intent-deliverable" checked={brief.intentDeliverable === option.id} onChange={() => setBrief({ ...brief, intentDeliverable: option.id as IntentDeliverable })} style={{ marginTop: '0.15rem', accentColor: '#0EA5E9' }} />
                  <span>
                    <strong style={{ color: '#E0F2FE' }}>{option.label}</strong>
                    <span style={{ display: 'block', color: '#7FB6D4', fontSize: '0.75rem' }}>{option.detail}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          </div>
          <div role="status" aria-live="polite" style={{ marginTop: '1rem', padding: '0.85rem 1rem', borderRadius: '8px', background: '#061320', border: '1px solid #1E4976', display: 'grid', gap: '0.45rem' }}>
            <div style={{ color: '#E0F2FE', fontSize: '0.88rem' }}>
              <strong style={{ color: '#38BDF8' }}>Deduced intent:</strong> {deduced.decisionLabel} · {deduced.deliverableLabel}
            </div>
            <p style={{ margin: 0, color: '#B8D8E6', fontSize: '0.84rem' }}>{deduced.summary}</p>
            <p style={{ margin: 0, color: '#B8D8E6', fontSize: '0.84rem' }}>{deduced.recommendation} <span style={{ color: '#FDE047' }}>{deduced.caveat}</span></p>
            <div>
              {deduced.nextStep === 'solver' ? (
                <a href={labHref} style={{ display: 'inline-block', padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0EA5E9', color: '#04101D', textDecoration: 'none', fontWeight: 600, fontSize: '0.84rem' }}>{deduced.nextLabel}</a>
              ) : (
                <button type="button" onClick={() => setStep(stepIndex)} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0EA5E9', color: '#04101D', border: 'none', font: 'inherit', fontWeight: 600, cursor: 'pointer', fontSize: '0.84rem' }}>{deduced.nextLabel}</button>
              )}
            </div>
          </div>
        </section>
        <section className="hydro-workbench" aria-labelledby="hydro-study-title" style={{ background: '#081A2C', border: '1px solid #1E4976', borderRadius: '10px', padding: '1.25rem', marginBottom: '2.5rem' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', marginBottom: '0.9rem' }}>
            <div>
              <h2 id="hydro-study-title" style={{ fontSize: '1.25rem', margin: 0, color: '#F0F9FF' }}>Design study: {brief.label}</h2>
              <p style={{ margin: '0.25rem 0 0', fontSize: '0.84rem', color: '#7FB6D4' }}>Saved locally · four steps to a reproducible screening deliverable</p>
            </div>
            <span style={{ display: 'inline-block', padding: '0.3rem 0.75rem', borderRadius: '999px', background: badge.bg, border: `1px solid ${badge.border}`, color: badge.fg, fontWeight: 600, fontSize: '0.8rem' }}>
              {verdict.level.toUpperCase()} · screening
            </span>
          </div>
          <ol className="hydro-stepper" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', listStyle: 'none', margin: '0 0 1.15rem', padding: 0 }}>
            {STUDY_STEPS.map((name, index) => (
              <li key={name}>
                <button type="button" onClick={() => setStep(index)} aria-current={step === index ? 'step' : undefined}
                  style={{ padding: '0.4rem 0.8rem', borderRadius: '6px', font: 'inherit', fontSize: '0.82rem', cursor: 'pointer', background: step === index ? '#0EA5E9' : '#061320', color: step === index ? '#04101D' : '#93C5FD', border: `1px solid ${step === index ? '#0EA5E9' : '#1E4976'}`, fontWeight: step === index ? 600 : 400 }}>
                  {name}
                </button>
              </li>
            ))}
          </ol>
          {step === 0 && (
            <div style={{ display: 'grid', gap: '1rem' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.75rem' }}>
                <label style={{ display: 'grid', gap: '0.3rem', fontSize: '0.82rem', color: '#B8D8E6' }}>
                  <span>Study use case</span>
                  <select value={brief.useCase} onChange={(e) => applyTemplate(e.target.value as StudyUseCase)}
                    style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }}>
                    <option value="e-foil">e-Foil craft</option>
                    <option value="racing">Racing T-foil</option>
                    <option value="auv">AUV hydroplane</option>
                  </select>
                </label>
                <StudyNumberField label="Craft mass" value={brief.craftMassKg} min={1} max={5000} step={5} unit="kg" onChange={(v) => setBrief({ ...brief, craftMassKg: v })} />
                <StudyNumberField label="Speed range low" value={brief.speedKnotsMin} min={4} max={48} step={0.5} unit="kt" onChange={(v) => setBrief({ ...brief, speedKnotsMin: Math.min(v, brief.speedKnotsMax - 1) })} />
                <StudyNumberField label="Speed range high" value={brief.speedKnotsMax} min={5} max={48} step={0.5} unit="kt" onChange={(v) => setBrief({ ...brief, speedKnotsMax: Math.max(v, brief.speedKnotsMin + 1) })} />
                <StudyNumberField label="Submergence depth" value={brief.depthMeters} min={0.15} max={20} step={0.05} unit="m" onChange={(v) => setBrief({ ...brief, depthMeters: v })} />
                <StudyNumberField label="Water temperature" value={brief.waterTempC} min={0} max={40} step={1} unit="°C" onChange={(v) => setBrief({ ...brief, waterTempC: v })} />
                <StudyNumberField label="Salinity" value={brief.salinityPsu} min={0} max={45} step={1} unit="PSU" onChange={(v) => setBrief({ ...brief, salinityPsu: v })} />
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', alignItems: 'center', fontSize: '0.84rem', color: '#B8D8E6' }}>
                <span>Derived: ρ <strong>{m.rho.toFixed(1)} kg/m³</strong>, ν <strong>{m.nu.toExponential(2)} m²/s</strong>, q <strong>{m.q.toFixed(0)} Pa</strong>, Re <strong>{m.reynolds.toFixed(0)}</strong>, σ <strong>{m.sigma.toFixed(2)}</strong>, reference lift <strong>{targetLift.toFixed(0)} N</strong>.</span>
                <button type="button" onClick={() => setStep(1)} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0EA5E9', color: '#04101D', border: 'none', font: 'inherit', fontWeight: 600, cursor: 'pointer' }}>Review geometry</button>
              </div>
            </div>
          )}
          {step === 1 && (
            <div style={{ display: 'grid', gap: '1rem' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.75rem' }}>
                <StudyNumberField label="Foil span" value={brief.spanMeters} min={0.4} max={2.2} step={0.02} unit="m" onChange={(v) => setBrief({ ...brief, spanMeters: v })} />
                <StudyNumberField label="Mean chord" value={brief.chordMeters} min={0.08} max={0.35} step={0.01} unit="m" onChange={(v) => setBrief({ ...brief, chordMeters: v })} />
                <StudyNumberField label="Angle of attack" value={brief.aoaDeg} min={-2} max={12} step={0.2} unit="deg" onChange={(v) => setBrief({ ...brief, aoaDeg: v })} />
              </div>
              <p style={{ margin: 0, fontSize: '0.86rem', color: '#B8D8E6' }}>
                Planform area <strong>{m.area.toFixed(3)} m²</strong>, aspect ratio <strong>{m.aspectRatio.toFixed(1)}</strong>. The verified 3D case uses {SOLVER_CASE_FACT.spanM} m span × {SOLVER_CASE_FACT.chordM} m chord at {SOLVER_CASE_FACT.aoaDeg}° pitch; compare the deltas below before trusting any solver number.
              </p>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
                  <thead><tr><th style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.4rem' }}>Quantity</th><th style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.4rem' }}>Study</th><th style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.4rem' }}>Verified 3D case</th><th style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.4rem' }}>Status</th></tr></thead>
                  <tbody>{compatibility.deltas.map((d) => (
                    <tr key={d.name}><td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{d.name}</td><td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{d.study.toFixed(2)} {d.unit}</td><td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{d.solver.toFixed(2)} {d.unit}</td><td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: d.within ? '#6EE7B7' : '#FDBA74' }}>{d.within ? 'Within verified envelope' : 'Outside verified envelope'}</td></tr>
                  ))}</tbody>
                </table>
              </div>
              <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
                <button type="button" onClick={() => setStep(0)} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer' }}>Back to mission</button>
                <button type="button" onClick={() => setStep(2)} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0EA5E9', color: '#04101D', border: 'none', font: 'inherit', fontWeight: 600, cursor: 'pointer' }}>Compute envelope</button>
              </div>
            </div>
          )}
          {step === 2 && (
            <div style={{ display: 'grid', gap: '0.9rem' }}>
              <p style={{ margin: 0, color: '#B8D8E6', fontSize: '0.88rem' }}>{verdict.text}</p>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
                  <thead><tr>{['kt', 'Alpha', 'Lift N', 'Drag N', 'L/D', 'Re', 'Sigma', '-Cp,min', 'Cavitation', 'Lift target'].map((h) => (
                    <th key={h} style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.4rem' }}>{h}</th>
                  ))}</tr></thead>
                  <tbody>{envelope.map((p, i) => (
                    <tr key={`${p.speedKnots}-${p.aoaDeg}-${i}`}>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.speedKnots.toFixed(1)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.aoaDeg.toFixed(1)}°</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.liftN.toFixed(0)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.dragN.toFixed(1)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.ldRatio.toFixed(1)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.reynolds.toFixed(0)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.sigma.toFixed(2)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{p.negCpMin.toFixed(2)}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: p.cavitating ? '#FDBA74' : '#6EE7B7' }}>{p.cavitating ? 'Inception' : 'Clear'}</td>
                      <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: p.meetsLiftTarget ? '#6EE7B7' : '#FDBA74' }}>{p.meetsLiftTarget ? 'Met' : 'Below'}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
              <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
                <button type="button" onClick={() => setStep(1)} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer' }}>Back to geometry</button>
                <button type="button" onClick={() => {
                  const rows = ['speed_kt,aoa_deg,depth_m,reynolds,sigma,cl,cd,L_D,lift_N,drag_N,negCpMin,cavitation,meets_lift_target'];
                  envelope.forEach((p) => rows.push([p.speedKnots, p.aoaDeg, p.depthMeters, p.reynolds, p.sigma, p.cl, p.cd, p.ldRatio, p.liftN, p.dragN, p.negCpMin, p.cavitating, p.meetsLiftTarget].map((v) => typeof v === 'number' ? v.toFixed(3) : String(v)).join(',')));
                  downloadBlob(rows.join('\n') + '\n', `${fileBase}-envelope.csv`, 'text/csv');
                }} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer' }}>Export envelope CSV</button>
                <button type="button" onClick={() => setStep(3)} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0EA5E9', color: '#04101D', border: 'none', font: 'inherit', fontWeight: 600, cursor: 'pointer' }}>Prepare solver &amp; report</button>
              </div>
            </div>
          )}
          {step === 3 && (
            <div style={{ display: 'grid', gap: '1rem' }}>
              <div style={{ background: '#061320', border: '1px solid #16324F', borderRadius: '8px', padding: '0.9rem 1rem' }}>
                <h3 style={{ margin: '0 0 0.5rem', fontSize: '0.98rem', color: '#7DD3FC' }}>Preflight to the live 3D solver</h3>
                <p style={{ margin: 0, fontSize: '0.86rem', color: '#B8D8E6' }}>
                  Case <code>hydrofoil</code> · live solve generates a parametric NACA 0012 case from this brief
                  ({brief.spanMeters.toFixed(2)} m span, {brief.chordMeters.toFixed(2)} m chord, {brief.aoaDeg.toFixed(1)}° pitch,
                  {((brief.speedKnotsMin + brief.speedKnotsMax) / 2).toFixed(1)} kt) with OpenFOAM v2312 simpleFoam + snappyHexMesh,
                  300 iterations · about 7 minutes · verified reference: {SOLVER_CASE_FACT.meshCells.toLocaleString()} cells,
                  checkMesh OK, Cd {SOLVER_CASE_FACT.cd.toFixed(5)}, Cl {SOLVER_CASE_FACT.cl.toFixed(5)} at 1 m × 2 m × 4°, 11.3 m/s.
                </p>
                <ul style={{ margin: '0.6rem 0 0 1.1rem', padding: 0, fontSize: '0.84rem', color: '#CBD5E1' }}>
                  {compatibility.caveats.map((c) => <li key={c}>{c}</li>)}
                </ul>
              </div>
              <div className="hydro-gci-panel" style={{ background: '#061320', border: '1px solid #16324F', borderRadius: '8px', padding: '0.9rem 1rem', display: 'grid', gap: '0.65rem' }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '0.75rem', alignItems: 'center' }}>
                  <div>
                    <h3 style={{ margin: '0 0 0.3rem', fontSize: '0.98rem', color: '#7DD3FC' }}>Mesh convergence (GCI)</h3>
                    <p style={{ margin: 0, fontSize: '0.84rem', color: '#B8D8E6' }}>
                      Run three nested meshes (coarse, medium, fine) and compute apparent order p,
                      Grid Convergence Index (GCI) on Cd/Cl, and the asymptotic-range ratio.
                      The structured 2D C-grid option verifies the NACA 0012 section at the same Reynolds number and angle
                      (infinite span; no wing-tip effects).
                    </p>
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                    <button type="button" onClick={() => runGci('snappy3d')} disabled={gciLoading || backend.status === 'offline'}
                      style={{ padding: '0.5rem 0.95rem', borderRadius: '6px', background: gciLoading || backend.status === 'offline' ? '#1E4976' : '#0EA5E9', color: gciLoading || backend.status === 'offline' ? '#94A3B8' : '#04101D', border: 'none', font: 'inherit', fontWeight: 600, cursor: gciLoading || backend.status === 'offline' ? 'not-allowed' : 'pointer', fontSize: '0.86rem' }}>
                      {gciLoading ? 'Running GCI…' : 'Run GCI (3 meshes)'}
                    </button>
                    <button type="button" onClick={() => runGci('structured2d')} disabled={gciLoading || backend.status === 'offline'}
                      style={{ padding: '0.5rem 0.95rem', borderRadius: '6px', background: '#0F2942', color: gciLoading || backend.status === 'offline' ? '#64748B' : '#7DD3FC', border: '1px solid #1E4976', font: 'inherit', fontWeight: 600, cursor: gciLoading || backend.status === 'offline' ? 'not-allowed' : 'pointer', fontSize: '0.86rem' }}>
                      Run structured 2D GCI
                    </button>
                    <button type="button" onClick={() => runGci('structuredX3d')} disabled={gciLoading || backend.status === 'offline'}
                      style={{ padding: '0.5rem 0.95rem', borderRadius: '6px', background: '#0F2942', color: gciLoading || backend.status === 'offline' ? '#64748B' : '#7DD3FC', border: '1px solid #1E4976', font: 'inherit', fontWeight: 600, cursor: gciLoading || backend.status === 'offline' ? 'not-allowed' : 'pointer', fontSize: '0.86rem' }}>
                      Run finite‑span 3D GCI
                    </button>
                  </div>
                </div>
                {!backend.solverAvailable && (
                  <p style={{ margin: 0, fontSize: '0.8rem', color: '#FDE047' }}>
                    Light/preview backend: this returns a labelled synthetic GCI preview, not OpenFOAM mesh-convergence evidence.
                  </p>
                )}
                {gciError && <p role="alert" style={{ margin: 0, fontSize: '0.84rem', color: '#FDBA74' }}>{gciError}</p>}
                {gciResult && (
                  <div style={{ display: 'grid', gap: '0.55rem', fontSize: '0.82rem', color: '#B8D8E6' }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
                      <span style={{ display: 'inline-block', padding: '0.2rem 0.65rem', borderRadius: '999px', border: `1px solid ${gciResult.status === 'completed' ? '#059669' : '#CA8A04'}`, background: gciResult.status === 'completed' ? 'rgba(16,185,129,0.14)' : 'rgba(250,204,21,0.14)', color: gciResult.status === 'completed' ? '#6EE7B7' : '#FDE047', fontWeight: 600 }}>
                        {gciResult.status === 'completed' ? 'GCI COMPLETE' : 'GCI INCONCLUSIVE'}
                      </span>
                      <span style={{ color: gciResult.synthetic ? '#FDE047' : '#7DD3FC' }}>
                        {gciResult.synthetic
                          ? 'SYNTHETIC PREVIEW · not OpenFOAM'
                          : gciResult.mesh_mode === 'structured2d'
                            ? `Structured 2D C-grid · ${gciResult.turbulence_model ?? 'kOmegaSST'}`
                            : gciResult.mesh_mode === 'structuredX3d'
                              ? `OpenFOAM finite‑span 3D structured · ${gciResult.turbulence_model ?? 'kOmegaSST'}`
                              : `OpenFOAM 3-mesh · ${gciResult.turbulence_model ?? 'RANS'}`}
                      </span>
                      <span style={{ color: gciMatches ? '#6EE7B7' : '#FDBA74' }}>
                        {gciMatches ? 'matches current inputs' : 'stale: rerun for current inputs'}
                      </span>
                    </div>
                    {gciResult.note && <p style={{ margin: 0 }}>{gciResult.note}</p>}
                    {gciResult.verification && (
                      <p style={{ margin: 0, color: '#93C5FD' }}>
                        2D section verification: chord {gciResult.verification.chord_m} m ·
                        U {gciResult.verification.speed_ms?.toFixed(4)} m/s ·
                        Re {gciResult.verification.reynolds?.toFixed(0)} ·
                        α {gciResult.verification.angle_of_attack_deg?.toFixed(1)}° · {gciResult.verification.note}
                      </p>
                    )}
                    {gciResult.levels.length > 0 && (
                      <div style={{ overflowX: 'auto' }}>
                        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
                          <thead><tr>{['Level', 'Cells', 'h (m)', 'Cd', 'Cl', 'y+ avg/max', 'Mesh', 'Elapsed'].map((h) => (
                            <th key={h} style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.3rem' }}>{h}</th>
                          ))}</tr></thead>
                          <tbody>{gciResult.levels.map((level) => (
                            <tr key={level.level}>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.level}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.cells.toLocaleString()}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.h_m ? level.h_m.toFixed(4) : '—'}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.cd.toFixed(5)}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.cl.toFixed(5)}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F', color: (level.y_plus?.body_avg ?? 0) > 300 ? '#FDE047' : '#E2F4FF' }}>{level.y_plus ? `${level.y_plus.body_avg.toFixed(0)} / ${level.y_plus.body_max.toFixed(0)}` : '—'}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F', color: level.mesh_ok ? '#6EE7B7' : '#FDBA74' }}>{level.mesh_ok ? 'OK' : 'Fail'}</td>
                              <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.elapsed_s ? `${level.elapsed_s.toFixed(1)} s` : '—'}</td>
                            </tr>
                          ))}</tbody>
                        </table>
                      </div>
                    )}
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.55rem' }}>
                      <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '6px', padding: '0.55rem' }}>
                        <div style={{ color: '#7FB6D4', fontSize: '0.72rem' }}>Cd GCI fine</div>
                        <strong style={{ fontSize: '1rem', color: '#E0F2FE' }}>{typeof cdGci?.gci_fine_percent === 'number' ? `${cdGci.gci_fine_percent.toFixed(2)}%` : '—'}</strong>
                      </div>
                      <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '6px', padding: '0.55rem' }}>
                        <div style={{ color: '#7FB6D4', fontSize: '0.72rem' }}>Apparent order p</div>
                        <strong style={{ fontSize: '1rem', color: '#E0F2FE' }}>{typeof cdGci?.order === 'number' ? cdGci.order.toFixed(2) : '—'}</strong>
                      </div>
                      <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '6px', padding: '0.55rem' }}>
                        <div style={{ color: '#7FB6D4', fontSize: '0.72rem' }}>Extrapolated Cd</div>
                        <strong style={{ fontSize: '1rem', color: '#E0F2FE' }}>{typeof cdGci?.extrapolated === 'number' ? cdGci.extrapolated.toFixed(5) : '—'}</strong>
                      </div>
                      <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '6px', padding: '0.55rem' }}>
                        <div style={{ color: '#7FB6D4', fontSize: '0.72rem' }}>Asymptotic ratio</div>
                        <strong style={{ fontSize: '1rem', color: '#E0F2FE' }}>{typeof cdGci?.asymptotic_ratio === 'number' ? cdGci.asymptotic_ratio.toFixed(2) : '—'}</strong>
                      </div>
                    </div>
                    {!gciResult.synthetic && gciMaxYPlus > 300 && (
                      <p style={{ margin: 0, color: '#FDE047' }}>
                        Wall y+ average reaches {gciMaxYPlus.toFixed(0)} (above the 300 wall-function guide): forces are provisional; wall-resolved layers or a much finer near-wall mesh are needed.
                      </p>
                    )}
                    {!gciResult.synthetic && gciMaxYPlus <= 300 && gciMaxYPlusLocal > 1000 && (
                      <p style={{ margin: 0, color: '#FDE047' }}>
                        Body-average y+ is {gciMaxYPlus.toFixed(0)} (under 300), but local max reaches {gciMaxYPlusLocal.toFixed(0)} on the remaining unlayered faces; layer coverage is not 100%.
                      </p>
                    )}
                    {!gciResult.synthetic && gciResult.status === 'completed' && gciResult.mesh_mode === 'structured2d' && (
                      <p role="note" style={{ margin: 0, color: '#6EE7B7' }}>
                        Section verification passed (Cd/Cl GCI ok) at matched Re/AoA. Finite-span 3D wing-tip and 3D separation effects remain outstanding; the 3D snappy run stays screening only.
                      </p>
                    )}
                    {!gciResult.synthetic && gciResult.status === 'completed' && gciResult.mesh_mode === 'structuredX3d' && (
                      <p role="note" style={{ margin: 0, color: '#6EE7B7' }}>
                        Finite‑span 3D GCI completed (Cd/Cl GCI ok) at matched Re/AoA. Review the level table and y+ report; wing‑tip and root effects are now included in the convergence assessment.
                      </p>
                    )}
                    {!gciResult.synthetic && gciResult.status !== 'completed' && gciResult.mesh_mode !== 'structured2d' && gciResult.mesh_mode !== 'structuredX3d' && (
                      <p role="note" style={{ margin: 0, color: '#93C5FD' }}>
                        The 3D mesh did not enter the asymptotic range; run the structured 2D NACA 0012 section verification (same Re and angle; infinite span, no tip effects) for a completed GCI benchmark.
                      </p>
                    )}
                    {!gciResult.synthetic && gciResult.mesh_mode === 'structuredX3d' && gciResult.status !== 'completed' && (
                      <p role="note" style={{ margin: 0, color: '#93C5FD' }}>
                        Finite‑span 3D GCI in progress (not yet converged). Three nested meshes are being computed; view the level table for partial Cd/Cl values.
                      </p>
                    )}
                    {gciResult.synthetic && (
                      <p style={{ margin: 0, color: '#93C5FD' }}>
                        This is a synthetic response-shape preview; run on the OpenFOAM host for real GCI evidence.
                      </p>
                    )}
                    {cdGci?.warning && <p style={{ margin: 0, color: '#FDE047' }}>{cdGci.warning}</p>}
                    {clGci?.warning && clGci.warning !== cdGci?.warning && <p style={{ margin: 0, color: '#FDE047' }}>Cl: {clGci.warning}</p>}
                    {gciResult.limitations && gciResult.limitations.length > 0 && (
                      <details>
                        <summary style={{ cursor: 'pointer', color: '#38BDF8' }}>GCI limits and what is not proven</summary>
                        <ul style={{ margin: '0.4rem 0 0 1.1rem', padding: 0 }}>
                          {gciResult.limitations.map((item) => <li key={item}>{item}</li>)}
                        </ul>
                      </details>
                    )}
                  </div>
                )}
              </div>
              <GeometryGciPanel
                backendOrigin={backend.backendOrigin || null}
                backendOnline={backend.status === 'online'}
                solverAvailable={backend.solverAvailable}
                defaultStudy={{
                  speed_ms: gciSpec.speed_ms,
                  aoa_deg: gciSpec.aoa_deg,
                  water_temp_c: gciSpec.water_temp_c,
                  salinity_psu: gciSpec.salinity_psu,
                  iterations: 200,
                }}
              />
              <details style={{ background: '#061320', border: '1px solid #16324F', borderRadius: '8px', padding: '0.75rem 1rem', fontSize: '0.84rem' }}>
                <summary style={{ cursor: 'pointer', color: '#38BDF8', fontWeight: 600 }}>Assumptions ledger</summary>
                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: '0.5rem' }}>
                  <tbody>{assumptionsLedger(brief).map((a) => (
                    <tr key={a.topic}><th style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.35rem', verticalAlign: 'top' }}>{a.topic}</th><td style={{ padding: '0.35rem', color: '#B8D8E6' }}>{a.value} — {a.consequence}</td></tr>
                  ))}</tbody>
                </table>
              </details>
              <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', alignItems: 'center' }}>
                <a href={labHref} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0EA5E9', color: '#04101D', fontWeight: 600, textDecoration: 'none', fontSize: '0.86rem' }}>Open 3D Lab with study inputs</a>
                <button type="button" onClick={() => downloadBlob(buildReportHtml(brief, envelope), `${fileBase}-screening-report.html`, 'text/html')} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.86rem' }}>Download report (HTML)</button>
                <button type="button" onClick={() => downloadBlob(JSON.stringify(buildReportManifest(brief, envelope), null, 2) + '\n', `${fileBase}-manifest.json`, 'application/json')} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.86rem' }}>Download manifest (JSON)</button>
                <button type="button" onClick={copyLink} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.86rem' }}>{copied ? 'Link copied' : 'Copy study link'}</button>
                <button type="button" onClick={() => { setBrief({ ...STUDY_USE_CASES['e-foil'] }); setStep(0); }} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: 'transparent', color: '#94A3B8', border: '1px solid #334155', font: 'inherit', cursor: 'pointer', fontSize: '0.86rem' }}>Reset study</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem', alignItems: 'end' }}>
                <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
                  <span>Trade-study candidate name</span>
                  <input value={candidateName} onChange={(e) => setCandidateName(e.target.value)} aria-label="Trade-study candidate name" maxLength={60}
                    style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit', minWidth: '220px' }} />
                </label>
                <button type="button" onClick={saveCandidate} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #38BDF8', font: 'inherit', fontWeight: 600, cursor: 'pointer', fontSize: '0.86rem' }}>Save design to trade study</button>
                <span style={{ paddingBottom: '0.5rem', fontSize: '0.8rem', color: '#7FB6D4' }}>{candidateCount} candidate{candidateCount === 1 ? '' : 's'} saved{gciMatches ? ' · GCI attached' : ''}</span>
              </div>
            </div>
          )}
        </section>
        <section className="hydro-trade-study" aria-labelledby="hydro-trade-title" style={{ background: '#081A2C', border: '1px solid #1E4976', borderRadius: '10px', padding: '1.25rem', marginBottom: '2.5rem' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '0.75rem', alignItems: 'flex-start', marginBottom: '0.8rem' }}>
            <div>
              <h2 id="hydro-trade-title" style={{ fontSize: '1.25rem', margin: 0, color: '#F0F9FF' }}>Trade-study comparison (2C)</h2>
              <p style={{ margin: '0.25rem 0 0', fontSize: '0.84rem', color: '#7FB6D4' }}>
                Compare saved design candidates side by side across cavitation clearance, best non-cavitating L/D, max safe speed, lift target, and GCI. Saved locally; no solver coefficients are fabricated.
              </p>
            </div>
            {tradeCandidates.length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                <button type="button" onClick={() => downloadBlob(tradeCandidatesCsv(tradeCandidates), 'foil-trade-study.csv', 'text/csv')} style={{ padding: '0.4rem 0.8rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.82rem' }}>Export comparison CSV</button>
                <button type="button" onClick={() => downloadBlob(tradeCandidatesHtml(tradeCandidates), 'foil-trade-study.html', 'text/html')} style={{ padding: '0.4rem 0.8rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.82rem' }}>Export comparison HTML</button>
                <button type="button" onClick={() => downloadBlob(JSON.stringify({ schemaVersion: 'foil-trade-study/1', generatedAt: new Date().toISOString(), candidates: tradeCandidates }, null, 2) + '\n', 'foil-trade-study.json', 'application/json')} style={{ padding: '0.4rem 0.8rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.82rem' }}>Export comparison JSON</button>
                <button type="button" onClick={() => setTradeCandidates([])} style={{ padding: '0.4rem 0.8rem', borderRadius: '6px', background: 'transparent', color: '#94A3B8', border: '1px solid #334155', font: 'inherit', cursor: 'pointer', fontSize: '0.82rem' }}>Clear trade study</button>
              </div>
            )}
          </div>
          {tradeCandidates.length === 0 ? (
            <p style={{ margin: 0, fontSize: '0.86rem', color: '#B8D8E6' }}>
              No saved candidates yet. Open <strong>Solver &amp; report</strong>, name the design, and press <strong>Save design to trade study</strong>; change span, chord, pitch, or use-case to add alternatives.
            </p>
          ) : (
            <div style={{ display: 'grid', gap: '0.9rem' }}>
              <div style={{ overflowX: 'auto' }}>
                <table aria-label="Trade-study comparison table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                  <thead><tr>{['Candidate', 'Span × chord', 'Alpha', 'Envelope', 'Max safe kt', 'Best L/D', 'Best L/D point', 'Lift target', 'GCI Cd', 'Actions'].map((h) => (
                    <th key={h} style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.4rem', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}</tr></thead>
                  <tbody>{tradeCandidates.map((candidate) => {
                    const isBestLd = tradeCandidates.length > 1 && candidate.metrics.bestLd === bestLdOverall;
                    const isBestSafe = tradeCandidates.length > 1 && candidate.metrics.maxSafeKnots !== null && candidate.metrics.maxSafeKnots === bestSafeOverall;
                    const isLowestGci = tradeCandidates.length > 1 && candidate.metrics.gciCdPercent !== null && candidate.metrics.gciCdPercent === lowestGciOverall;
                    return (
                      <tr key={candidate.id}>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: '#E0F2FE', fontWeight: 600 }}>{candidate.name}</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{candidate.brief.spanMeters.toFixed(2)} × {candidate.brief.chordMeters.toFixed(2)} m</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{candidate.brief.aoaDeg.toFixed(1)}°</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: candidate.verdictLevel === 'pass' ? '#6EE7B7' : candidate.verdictLevel === 'caution' ? '#FDE047' : '#FDBA74' }}>{candidate.verdictLevel} · {candidate.metrics.safePoints}/{candidate.metrics.totalPoints} safe</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: isBestSafe ? '#6EE7B7' : '#E2F4FF' }}>{candidate.metrics.maxSafeKnots !== null ? `${candidate.metrics.maxSafeKnots.toFixed(1)} kt${isBestSafe ? ' · best' : ''}` : 'none'}</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: isBestLd ? '#6EE7B7' : '#E2F4FF' }}>{candidate.metrics.bestLd.toFixed(1)}{isBestLd ? ' · best' : ''}</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{candidate.metrics.bestLdKnots.toFixed(1)} kt / {candidate.metrics.bestLdAoa.toFixed(1)}°</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F' }}>{candidate.metrics.liftMet}/{candidate.metrics.totalPoints} met ({candidate.metrics.requiredLiftN.toFixed(0)} N)</td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', color: isLowestGci ? '#6EE7B7' : '#E2F4FF' }}>
                          {candidate.metrics.gciCdPercent !== null && candidate.metrics.gciOrder !== null
                            ? `${candidate.metrics.gciCdPercent.toFixed(2)}% · p=${candidate.metrics.gciOrder.toFixed(2)}${candidate.metrics.gciSynthetic ? ' preview' : ''}${isLowestGci ? ' · best' : ''}`
                            : 'not run'}
                        </td>
                        <td style={{ padding: '0.4rem', borderTop: '1px solid #16324F', whiteSpace: 'nowrap' }}>
                          <button type="button" onClick={() => loadCandidate(candidate)} aria-label={`Load ${candidate.name}`} style={{ padding: '0.25rem 0.55rem', borderRadius: '5px', background: '#0F2942', color: '#7DD3FC', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.76rem', marginRight: '0.35rem' }}>Load</button>
                          <button type="button" onClick={() => setTradeCandidates((prev) => prev.filter((item) => item.id !== candidate.id))} aria-label={`Remove ${candidate.name}`} style={{ padding: '0.25rem 0.55rem', borderRadius: '5px', background: 'transparent', color: '#94A3B8', border: '1px solid #334155', font: 'inherit', cursor: 'pointer', fontSize: '0.76rem' }}>Remove</button>
                        </td>
                      </tr>
                    );
                  })}</tbody>
                </table>
              </div>
              <svg role="img" aria-label="Best L/D by candidate" viewBox={`0 0 680 ${40 + tradeCandidates.length * 34}`} style={{ width: '100%', maxWidth: '760px', height: 'auto', background: '#061320', borderRadius: '8px', border: '1px solid #16324F' }}>
                <title>Best L/D by candidate</title>
                <text x={16} y={22} fill="#7DD3FC" fontSize="13" fontWeight="600">Best non-cavitating L/D by candidate</text>
                {tradeCandidates.map((candidate, index) => {
                  const y = 42 + index * 34;
                  const width = Math.max(4, (candidate.metrics.bestLd / Math.max(1, bestLdOverall)) * 420);
                  return (
                    <g key={candidate.id}>
                      <text x={16} y={y + 14} fill="#CBD5E1" fontSize="12">{candidate.name.slice(0, 28)}</text>
                      <rect x={190} y={y} width={width} height={20} rx={4} fill={candidate.metrics.bestLd === bestLdOverall && tradeCandidates.length > 1 ? '#34D399' : '#38BDF8'} />
                      <text x={200 + width} y={y + 14} fill="#E2F4FF" fontSize="12">{candidate.metrics.bestLd.toFixed(1)}</text>
                    </g>
                  );
                })}
              </svg>
            </div>
          )}
        </section>
        <section className="hydro-physics-screens" aria-labelledby="hydro-physics-title" style={{ background: '#081A2C', border: '1px solid #1E4976', borderRadius: '10px', padding: '1.25rem', marginBottom: '2.5rem' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.75rem', marginBottom: '0.85rem' }}>
            <div>
              <h2 id="hydro-physics-title" style={{ fontSize: '1.25rem', margin: 0, color: '#F0F9FF' }}>Physics boundary screens</h2>
              <p style={{ margin: '0.25rem 0 0', fontSize: '0.84rem', color: '#7FB6D4' }}>
                Honest screening indicators for free-surface/ventilation proximity, cavitation inception, structural root bending, low-Reynolds transition and unsteady pitch motion. None replaces multiphase CFD, FEA, a transition solver, URANS, or class rules.
              </p>
            </div>
            <button type="button" onClick={() => downloadBlob(physicsScreensJson(physics), `foil-physics-screens-${slugify(brief.label)}.json`, 'application/json')} style={{ padding: '0.45rem 0.9rem', borderRadius: '6px', background: '#0F2942', color: '#E0F2FE', border: '1px solid #1E4976', font: 'inherit', cursor: 'pointer', fontSize: '0.84rem' }}>Download physics screens JSON</button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.65rem', marginBottom: '0.9rem' }}>
            <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
              <span>Outer material</span>
              <select aria-label="Physics outer material" value={physicsInputs.materialId} onChange={(e) => setPhysicsInputs({ ...physicsInputs, materialId: e.target.value as PhysicsInputs['materialId'] })} style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }}>
                {MATERIALS.map((material) => <option key={material.id} value={material.id}>{material.label} ({material.allowableMPa} MPa)</option>)}
              </select>
            </label>
            <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
              <span>Spar cap width (% chord)</span>
              <input type="number" aria-label="Spar cap width percent chord" min={10} max={90} step={5} value={Math.round(physicsInputs.capWidthRatio * 100)} onChange={(e) => setPhysicsInputs({ ...physicsInputs, capWidthRatio: Math.min(0.9, Math.max(0.1, Number(e.target.value) / 100)) })} style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }} />
            </label>
            <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
              <span>Spar cap thickness (mm)</span>
              <input type="number" aria-label="Spar cap thickness mm" min={0.5} max={12} step={0.5} value={physicsInputs.capThicknessMm} onChange={(e) => setPhysicsInputs({ ...physicsInputs, capThicknessMm: Math.min(12, Math.max(0.5, Number(e.target.value))) })} style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }} />
            </label>
            <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
              <span>Structural safety factor</span>
              <input type="number" aria-label="Structural safety factor" min={1.5} max={5} step={0.5} value={physicsInputs.safetyFactor} onChange={(e) => setPhysicsInputs({ ...physicsInputs, safetyFactor: Math.min(5, Math.max(1.5, Number(e.target.value))) })} style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }} />
            </label>
            <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
              <span>Pitch frequency (Hz)</span>
              <input type="number" aria-label="Pitch frequency Hz" min={0.1} max={5} step={0.1} value={physicsInputs.pitchFreqHz} onChange={(e) => setPhysicsInputs({ ...physicsInputs, pitchFreqHz: Math.min(5, Math.max(0.1, Number(e.target.value))) })} style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem 0.55rem', font: 'inherit' }} />
            </label>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '0.75rem' }}>
            {screenCard('Free surface & ventilation', physics.freeSurface.status, [
              `Depth Froude ${physics.freeSurface.frDepth.toFixed(2)} · depth/chord ${physics.freeSurface.depthChord.toFixed(1)}`,
            ], physics.freeSurface.note)}
            {screenCard('Cavitation inception', physics.cavitation.status, [
              `σ ${physics.cavitation.sigma.toFixed(2)} · margin ${physics.cavitation.margin.toFixed(2)} · −Cp,min ${physics.cavitation.negCpMin.toFixed(2)}`,
            ], physics.cavitation.note)}
            {screenCard('Structural root bending (class screen)', physics.structure.status, [
              `Root moment ${physics.structure.rootMomentNm.toFixed(0)} N·m · stress ${physics.structure.stressMPa.toFixed(0)} MPa`,
              `${physics.material.label} · allowable ${physics.structure.allowableMPa} MPa · target ${physics.structure.requiredAllowableMPa.toFixed(0)} MPa (SF ${physics.structure.safetyFactor})`,
            ], physics.structure.note)}
            {screenCard('Low-Re transition (AUV regime)', physics.lowRe.status, [
              `Re ${physics.lowRe.reynolds.toFixed(0)} · ${physics.lowRe.regime} · roughness sensitivity ${physics.lowRe.roughnessSensitivity}`,
            ], physics.lowRe.note)}
            {screenCard('Unsteady motion (racing regime)', physics.unsteady.status, [
              `Reduced frequency k ${physics.unsteady.reducedFrequency.toFixed(3)} · ${physics.unsteady.character}`,
            ], physics.unsteady.note)}
          </div>
          <details style={{ marginTop: '0.85rem', fontSize: '0.82rem', color: '#B8D8E6' }}>
            <summary style={{ cursor: 'pointer', color: '#38BDF8', fontWeight: 600 }}>What these screens do not prove</summary>
            <ul style={{ margin: '0.5rem 0 0 1.1rem', padding: 0 }}>
              {physics.modelNotes.map((note) => <li key={note}>{note}</li>)}
            </ul>
          </details>
        </section>
        <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem', marginBottom: '2.5rem' }}>
          <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '10px', overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
            <div style={{ height: '320px', position: 'relative', background: '#040E18' }} onWheelCapture={onWheelCapture}>
              <Canvas camera={{ position: [0, 1.4, 5.6], fov: 44 }}>
                <HydrofoilAssembly aoaDeg={params.aoaDeg} speedKnots={params.speedKnots} cavitating={m.cavitating} />
              </Canvas>
              <div style={{ position: 'absolute', top: '10px', left: '12px', fontSize: '0.78rem', background: 'rgba(6, 19, 32, 0.82)', padding: '0.3rem 0.6rem', borderRadius: '6px', border: '1px solid #1E3A5F', pointerEvents: 'none' }}>
                Drag to orbit · Ctrl+scroll to zoom · Free-surface plane (schematic) · Depth {params.depthMeters.toFixed(2)} m
              </div>
            </div>
            <div style={{ padding: '1.15rem', display: 'grid', gap: '0.85rem' }}>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85rem' }}><span>Boat / Vehicle Speed</span><strong>{params.speedKnots.toFixed(1)} kt ({m.vMs.toFixed(2)} m/s)</strong></div>
                <input type="range" aria-label="Boat or vehicle speed in knots" min={4} max={48} step={0.5} value={params.speedKnots} onChange={(e) => {
                  const v = Number(e.target.value);
                  const half = Math.min(4, v - 4, 48 - v);
                  setBrief({ ...brief, speedKnotsMin: v - half, speedKnotsMax: v + half });
                }} style={{ width: '100%' }} />
              </div>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85rem' }}><span>Angle of Attack (α)</span><strong>{params.aoaDeg.toFixed(1)}°</strong></div>
                <input type="range" aria-label="Angle of attack in degrees" min={-2} max={12} step={0.2} value={params.aoaDeg} onChange={(e) => setBrief({ ...brief, aoaDeg: Number(e.target.value) })} style={{ width: '100%' }} />
              </div>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85rem' }}><span>Submergence Depth (h)</span><strong>{params.depthMeters.toFixed(2)} m</strong></div>
                <input type="range" aria-label="Submergence depth in metres" min={0.15} max={20} step={0.05} value={params.depthMeters} onChange={(e) => setBrief({ ...brief, depthMeters: Number(e.target.value) })} style={{ width: '100%' }} />
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem' }}><span>Span (b)</span><strong>{params.spanMeters.toFixed(2)} m</strong></div>
                  <input type="range" aria-label="Foil span in metres" min={0.4} max={2.2} step={0.02} value={params.spanMeters} onChange={(e) => setBrief({ ...brief, spanMeters: Number(e.target.value) })} style={{ width: '100%' }} />
                </div>
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem' }}><span>Mean Chord (c)</span><strong>{params.chordMeters.toFixed(2)} m</strong></div>
                  <input type="range" aria-label="Mean chord in metres" min={0.08} max={0.35} step={0.01} value={params.chordMeters} onChange={(e) => setBrief({ ...brief, chordMeters: Number(e.target.value) })} style={{ width: '100%' }} />
                </div>
              </div>
            </div>
          </div>
          <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '10px', padding: '1.25rem', display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: '1rem' }}>
            <div style={{ padding: '0.85rem 1rem', borderRadius: '8px', background: m.cavitating ? 'rgba(249, 115, 22, 0.16)' : 'rgba(16, 185, 129, 0.14)', border: `1px solid ${m.cavitating ? '#F97316' : '#10B981'}` }}>
              <div style={{ fontWeight: 700, color: m.cavitating ? '#FDBA74' : '#6EE7B7', fontSize: '0.95rem' }}>
                {m.cavitating ? `CAVITATION INCEPTION DETECTED (-Cp,min = ${m.negCpMin.toFixed(2)} ≥ σ = ${m.sigma.toFixed(2)})` : `CAVITATION-FREE ENVELOPE (Margin Δσ = +${m.margin.toFixed(2)})`}
              </div>
              <div style={{ fontSize: '0.82rem', color: '#CBD5E1', marginTop: '0.25rem' }}>
                {m.cavitating ? 'Suction peak drops below seawater vapor pressure. Reduce speed or angle, or increase submergence depth.' : 'Local static pressure remains safely above vapor pressure across the entire suction surface.'}
              </div>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '0.75rem' }}>
              <div style={{ background: '#061320', padding: '0.75rem', borderRadius: '8px', border: '1px solid #132C46' }}>
                <div style={{ fontSize: '0.75rem', color: '#7FB6D4' }}>Total Hydrodynamic Lift</div>
                <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{m.liftN.toFixed(0)} N <span style={{ fontSize: '0.85rem', color: '#94A3B8' }}>({m.liftKgf.toFixed(1)} kgf)</span></div>
              </div>
              <div style={{ background: '#061320', padding: '0.75rem', borderRadius: '8px', border: '1px solid #132C46' }}>
                <div style={{ fontSize: '0.75rem', color: '#7FB6D4' }}>Total Foil Drag / L:D</div>
                <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{m.dragN.toFixed(1)} N <span style={{ fontSize: '0.85rem', color: '#38BDF8' }}>({m.ldRatio.toFixed(1)} L/D)</span></div>
              </div>
              <div style={{ background: '#061320', padding: '0.75rem', borderRadius: '8px', border: '1px solid #132C46' }}>
                <div style={{ fontSize: '0.75rem', color: '#7FB6D4' }}>Cavitation Number (σ)</div>
                <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{m.sigma.toFixed(2)}</div>
              </div>
              <div style={{ background: '#061320', padding: '0.75rem', borderRadius: '8px', border: '1px solid #132C46' }}>
                <div style={{ fontSize: '0.75rem', color: '#7FB6D4' }}>Peak Suction (-Cp,min)</div>
                <div style={{ fontSize: '1.25rem', fontWeight: 700, color: m.cavitating ? '#FB923C' : '#34D399' }}>{m.negCpMin.toFixed(2)}</div>
              </div>
              <div style={{ background: '#061320', padding: '0.75rem', borderRadius: '8px', border: '1px solid #132C46' }}>
                <div style={{ fontSize: '0.75rem', color: '#7FB6D4' }}>Chord Reynolds (Re)</div>
                <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{m.reynolds.toFixed(0)}</div>
              </div>
              <div style={{ background: '#061320', padding: '0.75rem', borderRadius: '8px', border: '1px solid #132C46' }}>
                <div style={{ fontSize: '0.75rem', color: '#7FB6D4' }}>Dynamic pressure (q)</div>
                <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{m.q.toFixed(0)} Pa</div>
              </div>
            </div>
            <div>
              <div style={{ fontSize: '0.82rem', color: '#93C5FD', marginBottom: '0.4rem' }}>Chordwise Pressure Distribution (Cp) vs. Cavitation Threshold</div>
              <CpCavitationChart stations={m.stations} sigma={m.sigma} cavitating={m.cavitating} />
            </div>
          </div>
        </section>
        <section>
          <h2 style={{ fontSize: '1.45rem', marginBottom: '0.4rem' }}>Deployment &amp; Licensing Tiers</h2>
          <p style={{ color: '#7FB6D4', fontSize: '0.9rem', marginBottom: '1.25rem' }}>Local-first architecture: the browser screening runs free on GitHub Pages. Paid automated sweeps and cloud workers are planned, not yet purchasable; the buttons below only open a conversation.</p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '1.15rem' }}>
            {[
              { name: 'Community Open-Core', price: '$0 / forever', desc: 'Browser 3D hydrofoil preview, cavitation number calculator, and self-hosted Docker connector.', cta: 'Active in Browser' },
              { name: 'Custom Shaper White-Label', price: 'Contact for scope', desc: 'Embeddable foil configurator for e-foil and yacht brands, with export handled on your own host.', cta: 'Ask via GitHub', href: 'https://github.com/swipswaps/foil-cfd-site/issues' }
            ].map((tier) => (
              <div key={tier.name} style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '10px', padding: '1.25rem', display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: '1rem' }}>
                <div>
                  <div style={{ fontSize: '0.85rem', color: '#38BDF8', fontWeight: 600 }}>{tier.name}</div>
                  <div style={{ fontSize: '1.5rem', fontWeight: 700, margin: '0.35rem 0 0.6rem' }}>{tier.price}</div>
                  <p style={{ fontSize: '0.86rem', color: '#94C3DF', lineHeight: 1.5, margin: 0 }}>{tier.desc}</p>
                </div>
                {'href' in tier ? (
                  <a
                    href={tier.href}
                    target="_blank"
                    rel="noreferrer"
                    style={{ background: '#0EA5E9', color: '#04101D', border: 'none', borderRadius: '6px', padding: '0.55rem 0.9rem', fontWeight: 600, cursor: 'pointer', textDecoration: 'none', textAlign: 'center' }}
                  >
                    {tier.cta}
                  </a>
                ) : (
                  <span style={{ background: '#0F2942', color: '#7DD3FC', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.55rem 0.9rem', fontWeight: 600, textAlign: 'center' }}>
                    {tier.cta}
                  </span>
                )}
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
