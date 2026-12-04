/**
 * Geometry-agnostic screening model.
 *
 * foil.cfd began with foils and hydrofoils, but the same browser viewer and
 * OpenFOAM backend can screen any uploaded body: buildings, solar arrays,
 * tents, and vegetation. This module keeps the screening math and the
 * provenance wording in one place so the UI cannot accidentally present a
 * rough estimate as a code-compliant design.
 *
 * Primary sources, verified 2026-12-04.
 *
 * NASA Glenn Research Center, "Lift Equation":
 *   "The lift equation states that lift L is equal to the lift coefficient Cl
 *    times the density rho (ρ) times half of the velocity V squared times the
 *    wing area A."
 *   https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/lift-equation/
 *
 * NASA Glenn Research Center, "Drag Equation":
 *   "The drag equation states that drag D is equal to the drag coefficient Cd
 *    times the density rho (ρ) times half of the velocity V squared times the
 *    reference area A."
 *   https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/
 *
 * NASA also warns that the reference area is a modelling choice:
 *   "In practice, drag coefficients are reported based on a wide variety of
 *    object areas."
 *   https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/
 *
 * For buildings and rooftop solar, a single q * Cd * A value is not a design
 * load. ASCE/SEI 7-22 (ISBN 978-0-7844-1578-8) states:
 *   "ASCE 7 is the nationally adopted loading standard for general structural
 *    design. This standard prescribes design loads for all hazards including
 *    dead, live, soil, flood, tsunami, snow, rain, atmospheric ice, seismic,
 *    wind, and fire, as well as how to evaluate load combinations."
 *   https://www.asce.org/publications-and-news/codes-and-standards/asce-sei-7-22
 *
 * Vegetation is empirical and species-specific. Cullen (2002), "Trees and
 * Wind: Wind Scales and Speeds", Arboriculture & Urban Forestry 28(5), says:
 *   "Wind load is a function of wind speed."
 *   https://doi.org/10.48044/jauf.2002.036
 */

export type GeometryKind =
  | 'foil'
  | 'hydrofoil'
  | 'building'
  | 'solar'
  | 'tent'
  | 'vegetation';

/**
 * `screening` means "useful first estimate, not a design deliverable".
 * `preview` means synthetic data is driving the chart. `solver` means a
 * completed OpenFOAM job produced the field data. Only `code-compliant` would
 * imply a standards review, and this product never claims that automatically.
 */
export type Provenance = 'preview' | 'screening' | 'solver' | 'code-compliant';

export interface UseCasePreset {
  kind: GeometryKind;
  label: string;
  fluid: 'air' | 'water';
  densityKgM3: number;
  defaultAreaM2: number;
  defaultDragCoefficient: number;
  defaultLiftCoefficient?: number;
  /** Where the reference area comes from, shown next to the input. */
  areaBasis: string;
  /** The honest boundary the UI must repeat for this use case. */
  note: string;
}

/**
 * The coefficients below are deliberately labelled "illustrative". They are
 * placeholders for a customer's tested or standard value, not published design
 * values. The UI shows the provenance badge next to every result.
 */
export const USE_CASES: UseCasePreset[] = [
  {
    kind: 'foil',
    label: 'Aerofoil / wing',
    fluid: 'air',
    densityKgM3: 1.225,
    defaultAreaM2: 1,
    defaultDragCoefficient: 0.02,
    defaultLiftCoefficient: 0.5,
    areaBasis: 'wing planform area',
    note: 'Screening estimate. Use a measured or solver-derived Cl/Cd before design.',
  },
  {
    kind: 'hydrofoil',
    label: 'Hydrofoil',
    fluid: 'water',
    densityKgM3: 1025,
    defaultAreaM2: 1,
    defaultDragCoefficient: 0.05,
    defaultLiftCoefficient: 0.6,
    areaBasis: 'foil planform area',
    note: 'Screening estimate. Cavitation and free-surface effects need a dedicated check.',
  },
  {
    kind: 'building',
    label: 'Building / facade',
    fluid: 'air',
    densityKgM3: 1.225,
    defaultAreaM2: 50,
    defaultDragCoefficient: 1.2,
    areaBasis: 'projected frontal area',
    note: 'Screening estimate, not a code-compliant design. Building wind loads follow ASCE 7-22 and require a licensed engineer.',
  },
  {
    kind: 'solar',
    label: 'Solar array',
    fluid: 'air',
    densityKgM3: 1.225,
    defaultAreaM2: 5,
    defaultDragCoefficient: 1,
    areaBasis: 'panel or array area',
    note: 'Screening estimate, not a code-compliant design. Rooftop and ground-mounted solar arrays have ASCE 7-22 wind provisions and edge/uplift factors.',
  },
  {
    kind: 'tent',
    label: 'Tent / awning',
    fluid: 'air',
    densityKgM3: 1.225,
    defaultAreaM2: 20,
    defaultDragCoefficient: 1.3,
    areaBasis: 'projected fabric area',
    note: 'Screening estimate for uplift and anchorage. Fabric porosity, flexibility, and local code requirements need a specialist review.',
  },
  {
    kind: 'vegetation',
    label: 'Tree / foliage',
    fluid: 'air',
    densityKgM3: 1.225,
    defaultAreaM2: 30,
    defaultDragCoefficient: 0.8,
    areaBasis: 'crown sail area',
    note: 'Empirical screening only. Tree wind load depends on species, porosity, season, and failure mode; use measured sail area and a validated model.',
  },
];

export function getUseCasePreset(kind: GeometryKind): UseCasePreset {
  return USE_CASES.find((preset) => preset.kind === kind) ?? USE_CASES[0];
}

/** q = 0.5 * rho * V^2, the dynamic pressure named in both NASA equations. */
export function dynamicPressurePa(densityKgM3: number, velocityMs: number): number {
  return 0.5 * densityKgM3 * velocityMs * velocityMs;
}

export interface ScreeningInput {
  densityKgM3: number;
  velocityMs: number;
  referenceAreaM2: number;
  dragCoefficient: number;
  liftCoefficient?: number;
}

export interface ScreeningResult {
  dynamicPressurePa: number;
  dragN: number;
  liftN: number | null;
}

/**
 * Screening forces in SI units.
 *
 * Keep the reference area in the result: NASA notes that drag coefficients are
 * reported against different areas, so a bare Cd is not comparable across
 * sources. The UI must show both the coefficient and the area used.
 */
export function screeningForces(input: ScreeningInput): ScreeningResult {
  const q = dynamicPressurePa(input.densityKgM3, input.velocityMs);
  return {
    dynamicPressurePa: q,
    dragN: input.dragCoefficient * q * input.referenceAreaM2,
    liftN:
      input.liftCoefficient === undefined
        ? null
        : input.liftCoefficient * q * input.referenceAreaM2,
  };
}

/** Standards boundary copied into the UI and the exported report. */
export function standardsNote(kind: GeometryKind): string {
  return getUseCasePreset(kind).note;
}

/** True for cases where a code or specialist review is mandatory. */
export function needsCodeReview(kind: GeometryKind): boolean {
  return kind === 'building' || kind === 'solar' || kind === 'tent';
}
