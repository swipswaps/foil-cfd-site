import type { HydroMetrics, StudyBrief } from './study';

export type MaterialId = 'carbon-epoxy' | 'aluminium-6061' | 'titanium-6al4v' | 'stainless-316';
export type ScreenStatus = 'clear' | 'caution' | 'risk' | 'pass' | 'fail' | 'inception';

export interface MaterialOption {
  id: MaterialId;
  label: string;
  allowableMPa: number;
  densityKgM3: number;
}

export interface PhysicsInputs {
  materialId: MaterialId;
  capWidthRatio: number;
  capThicknessMm: number;
  safetyFactor: number;
  pitchFreqHz: number;
}

export interface FreeSurfaceScreen {
  frDepth: number;
  depthChord: number;
  status: ScreenStatus;
  note: string;
}

export interface CavitationScreen {
  sigma: number;
  margin: number;
  negCpMin: number;
  status: ScreenStatus;
  note: string;
}

export interface StructuralScreen {
  rootMomentNm: number;
  stressMPa: number;
  allowableMPa: number;
  requiredAllowableMPa: number;
  safetyFactor: number;
  capsFit: boolean;
  status: ScreenStatus;
  note: string;
}

export interface LowReScreen {
  reynolds: number;
  regime: 'laminar' | 'transitional' | 'turbulent';
  roughnessSensitivity: 'high' | 'moderate';
  status: ScreenStatus;
  note: string;
}

export interface UnsteadyScreen {
  reducedFrequency: number;
  character: 'quasi-steady' | 'moderate unsteady' | 'highly unsteady';
  status: ScreenStatus;
  note: string;
}

export interface PhysicsScreenResult {
  inputs: PhysicsInputs;
  material: MaterialOption;
  freeSurface: FreeSurfaceScreen;
  cavitation: CavitationScreen;
  structure: StructuralScreen;
  lowRe: LowReScreen;
  unsteady: UnsteadyScreen;
  modelNotes: string[];
}

export const MATERIALS: MaterialOption[] = [
  { id: 'carbon-epoxy', label: 'Carbon/epoxy UD laminate', allowableMPa: 600, densityKgM3: 1600 },
  { id: 'aluminium-6061', label: 'Aluminium 6061-T6', allowableMPa: 276, densityKgM3: 2700 },
  { id: 'titanium-6al4v', label: 'Titanium Ti-6Al-4V', allowableMPa: 880, densityKgM3: 4430 },
  { id: 'stainless-316', label: 'Stainless 316', allowableMPa: 205, densityKgM3: 8000 },
];

export const DEFAULT_PHYSICS_INPUTS: PhysicsInputs = {
  materialId: 'carbon-epoxy',
  capWidthRatio: 0.45,
  capThicknessMm: 4,
  safetyFactor: 3,
  pitchFreqHz: 1,
};

const GRAVITY = 9.80665;

export function normalizePhysicsInputs(raw: unknown): PhysicsInputs {
  if (!raw || typeof raw !== 'object') return { ...DEFAULT_PHYSICS_INPUTS };
  const value = raw as Partial<PhysicsInputs>;
  const material = MATERIALS.some((m) => m.id === value.materialId)
    ? value.materialId as MaterialId
    : DEFAULT_PHYSICS_INPUTS.materialId;
  const number = (input: unknown, fallback: number, min: number, max: number): number =>
    typeof input === 'number' && Number.isFinite(input) ? Math.min(max, Math.max(min, input)) : fallback;
  return {
    materialId: material,
    capWidthRatio: number(value.capWidthRatio, DEFAULT_PHYSICS_INPUTS.capWidthRatio, 0.1, 0.9),
    capThicknessMm: number(value.capThicknessMm, DEFAULT_PHYSICS_INPUTS.capThicknessMm, 0.5, 12),
    safetyFactor: number(value.safetyFactor, DEFAULT_PHYSICS_INPUTS.safetyFactor, 1.5, 5),
    pitchFreqHz: number(value.pitchFreqHz, DEFAULT_PHYSICS_INPUTS.pitchFreqHz, 0.1, 5),
  };
}

export function screenPhysics(brief: StudyBrief, m: HydroMetrics, rawInputs: PhysicsInputs): PhysicsScreenResult {
  const inputs = normalizePhysicsInputs(rawInputs);
  const material = MATERIALS.find((item) => item.id === inputs.materialId) ?? MATERIALS[0];
  const depthChord = brief.depthMeters / brief.chordMeters;
  const frDepth = m.vMs / Math.sqrt(GRAVITY * brief.depthMeters);
  const freeSurfaceStatus: ScreenStatus = depthChord < 1 ? 'risk' : depthChord < 2 ? 'caution' : 'clear';
  const freeSurface: FreeSurfaceScreen = {
    frDepth,
    depthChord,
    status: freeSurfaceStatus,
    note:
      freeSurfaceStatus === 'clear'
        ? `Submergence is ${depthChord.toFixed(1)} chords with depth Froude ${frDepth.toFixed(2)}; free-surface and ventilation CFD are not included.`
        : freeSurfaceStatus === 'caution'
          ? `Submergence is only ${depthChord.toFixed(1)} chords; ventilation/free-surface proximity needs a multiphase or captive test.`
          : `Submergence is ${depthChord.toFixed(1)} chord; surface ventilation is likely and this screening model cannot predict it.`,
  };

  const cavStatus: ScreenStatus = m.cavitating || m.margin <= 0
    ? 'inception'
    : m.margin < 0.5 ? 'caution' : 'clear';
  const cavitation: CavitationScreen = {
    sigma: m.sigma,
    margin: m.margin,
    negCpMin: m.negCpMin,
    status: cavStatus,
    note:
      cavStatus === 'inception'
        ? 'Peak suction reaches or exceeds the cavitation threshold; reduce speed/angle or increase depth before any solver run.'
        : cavStatus === 'caution'
          ? 'Thin inception margin; pressure-side and unsteady cavitation are not modelled.'
          : 'Non-cavitating pressure envelope clears sigma; cavity extent, sheet/cloud dynamics and erosion are not modelled.',
  };

  const maxThickness = 0.12 * brief.chordMeters;
  const capThickness = inputs.capThicknessMm / 1000;
  const capsFit = 2 * capThickness <= maxThickness;
  const effectiveDepth = Math.max(maxThickness - 2 * capThickness, 0.25 * maxThickness);
  const capWidth = inputs.capWidthRatio * brief.chordMeters;
  const rootMomentNm = Math.abs(m.liftN) * brief.spanMeters * (2 / (3 * Math.PI));
  const stressPa = rootMomentNm / (capWidth * capThickness * effectiveDepth);
  const stressMPa = stressPa / 1e6;
  const requiredAllowableMPa = material.allowableMPa / inputs.safetyFactor;
  const structuralStatus: ScreenStatus = !capsFit || stressMPa > material.allowableMPa
    ? 'fail'
    : stressMPa <= requiredAllowableMPa ? 'pass' : 'caution';
  const structure: StructuralScreen = {
    rootMomentNm,
    stressMPa,
    allowableMPa: material.allowableMPa,
    requiredAllowableMPa,
    safetyFactor: inputs.safetyFactor,
    capsFit,
    status: structuralStatus,
    note: !capsFit
      ? 'Spar cap stack exceeds the 12% section thickness; reduce cap thickness or increase chord.'
      : structuralStatus === 'pass'
        ? `Spar-cap bending stress ${stressMPa.toFixed(0)} MPa is within ${material.allowableMPa} MPa / safety ${inputs.safetyFactor}; joints, buckling, fatigue and class rules are not checked.`
        : structuralStatus === 'caution'
          ? `Stress ${stressMPa.toFixed(0)} MPa is below allowable ${material.allowableMPa} MPa but misses the ${requiredAllowableMPa.toFixed(0)} MPa target with safety ${inputs.safetyFactor}.`
          : `Stress ${stressMPa.toFixed(0)} MPa exceeds the ${material.allowableMPa} MPa allowable; resize spar caps or material.`,
  };

  const lowReStatus: ScreenStatus = m.reynolds < 2e5 || m.reynolds < 1e6
    ? (m.reynolds < 2e5 ? 'risk' : 'caution')
    : 'clear';
  const regime: LowReScreen['regime'] = m.reynolds < 2e5
    ? 'laminar'
    : m.reynolds < 1e6 ? 'transitional' : 'turbulent';
  const lowRe: LowReScreen = {
    reynolds: m.reynolds,
    regime,
    roughnessSensitivity: regime === 'turbulent' ? 'moderate' : 'high',
    status: lowReStatus,
    note:
      regime === 'turbulent'
        ? `Chord Reynolds ${m.reynolds.toFixed(0)} is turbulent; the k-epsilon wing solver is appropriate for screening but roughness/transition effects are not resolved.`
        : `Chord Reynolds ${m.reynolds.toFixed(0)} is ${regime}; the current k-epsilon solver assumes high-Re turbulence and is not valid here without a transition model.`,
  };

  const reducedFrequency = (Math.PI * inputs.pitchFreqHz * brief.chordMeters) / Math.max(0.1, m.vMs);
  const character: UnsteadyScreen['character'] = reducedFrequency < 0.02
    ? 'quasi-steady'
    : reducedFrequency < 0.08 ? 'moderate unsteady' : 'highly unsteady';
  const unsteadyStatus: ScreenStatus = reducedFrequency < 0.02 ? 'clear' : reducedFrequency < 0.08 ? 'caution' : 'risk';
  const unsteady: UnsteadyScreen = {
    reducedFrequency,
    character,
    status: unsteadyStatus,
    note:
      character === 'quasi-steady'
        ? 'Pitch reduced frequency is below 0.02; quasi-steady screening is defensible, but control-surface dynamics and ventilation are not modelled.'
        : `${character} pitch motion (k = ${reducedFrequency.toFixed(3)}); phase lag, added mass, dynamic stall and free-surface coupling require an unsteady solver or test.`,
  };

  return {
    inputs,
    material,
    freeSurface,
    cavitation,
    structure,
    lowRe,
    unsteady,
    modelNotes: [
      'These are engineering screening indicators with stated correlations, not multiphase CFD, FEA, or class certification.',
      'Structural bending uses an elliptic-lift root moment and a two-cap spar proxy; joints, buckling, fatigue and material allowables are not certified.',
      'Low-Re and unsteady indicators flag when the steady k-epsilon solver is outside its credible regime.',
    ],
  };
}

export function physicsScreensJson(result: PhysicsScreenResult): string {
  return JSON.stringify({ schemaVersion: 'foil-physics-screens/1', generatedAt: new Date().toISOString(), ...result }, null, 2) + '\n';
}
