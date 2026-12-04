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

/**
 * Surface pressure examples for high-wind planning.
 *
 * The same dynamic pressure q = 0.5 * rho * V^2 is used, then p = Cp * q.
 * A positive Cp is pressure acting inward/downward on the surface; a negative
 * Cp is suction acting outward/upward. The sign is the point of this card:
 * "wind load" is not always uplift.
 *
 * Primary source for the flat-versus-steep Japanese roof comparison:
 * Yoshio Taniguchi (谷口吉郎), "Wind Pressures on Sloped Roofs", Transactions
 * of the Institute of Japanese Architects 26 (1942): 73-79.
 * https://doi.org/10.3130/aijsaxxxx.26.0_73
 *
 * Verbatim (old orthography retained):
 *   「陸屋根に於ては −0.7 の負壓、10°勾配の風上側屋根面に於ては、−0.4 の
 *    負壓、30°勾配に於ては −0.1 の小さなる負壓となり、45°に於ては
 *    +0.2 の正壓となり、60°となれば +0.4 の正壓となってゐる」
 *
 * Translation:
 *   "For a flat roof [the coefficient] is −0.7 negative pressure; for a 10°
 *    windward roof surface, −0.4; for 30°, a small negative pressure of −0.1;
 *    at 45° it becomes +0.2 positive pressure; at 60° it becomes +0.4 positive
 *    pressure."
 *
 * Caution: curvature alone does not guarantee inward pressure. Ishizaki and
 * Yoshikawa (1972), "A Wind Tunnel Model Experiment of Wind Loading on Curved
 * Roofs", Bulletin of the Disaster Prevention Research Institute, Kyoto
 * University 21(4): 247-263, found:
 *   "The maximum suction coefficients are —1.48 for Model-B type and —1.53
 *    for Model-C type, which are smaller than —1.83 for Model-A type. The mean
 *    coefficients over the whole roof are rather larger for the curved roofs
 *    than for the flat roofs."
 * https://repository.kulib.kyoto-u.ac.jp/bitstreams/27f6e894-7fef-401c-aa28-2e9204797edd/download
 *
 * So the card shows the sign, the source, and a caveat; it does not claim that
 * every Japanese-style curve produces inward pressure.
 */
export type SurfaceKind =
  | 'flat-roof'
  | 'curved-roof-45'
  | 'curved-roof-60'
  | 'windward-wall'
  | 'leeward-wall';

export interface SurfaceCase {
  kind: SurfaceKind;
  label: string;
  cp: number;
  expected: 'inward' | 'outward';
  note: string;
  source: string;
}

export const SURFACE_CASES: SurfaceCase[] = [
  {
    kind: 'flat-roof',
    label: 'Flat roof',
    cp: -0.7,
    expected: 'outward',
    note: 'Suction dominates flat roofs near edges and corners; the exact coefficient depends on geometry, edge zones, and internal pressure.',
    source: 'Taniguchi (1942) measured −0.7 for a flat roof; use ASCE 7-22 roof zones for design.',
  },
  {
    kind: 'curved-roof-45',
    label: 'Curved Japanese roof · 45° windward',
    cp: 0.2,
    expected: 'inward',
    note: 'A steep/curved windward surface can turn suction into inward pressure at 45°. Verify slope, sag, wall height, and wind angle.',
    source: 'Taniguchi (1942): 45° windward surface +0.2.',
  },
  {
    kind: 'curved-roof-60',
    label: 'Curved Japanese roof · 60° windward',
    cp: 0.4,
    expected: 'inward',
    note: 'At 60° the measured windward coefficient is positive. This is the Japanese-curve effect, not a universal rule for every curved roof.',
    source: 'Taniguchi (1942): 60° windward surface +0.4. Curvature alone is not a guarantee (Ishizaki & Yoshikawa 1972).',
  },
  {
    kind: 'windward-wall',
    label: 'Windward wall',
    cp: 0.8,
    expected: 'inward',
    note: 'Windward walls carry positive/inward pressure. Use the ASCE 7-22 wall coefficients for design; the value here is illustrative.',
    source: 'ASCE/SEI 7-22 (ISBN 978-0-7844-1578-8).',
  },
  {
    kind: 'leeward-wall',
    label: 'Leeward wall',
    cp: -0.5,
    expected: 'outward',
    note: 'Leeward walls carry suction/outward pressure. Use the ASCE 7-22 wall coefficients for design; the value here is illustrative.',
    source: 'ASCE/SEI 7-22 (ISBN 978-0-7844-1578-8).',
  },
];

export function getSurfaceCase(kind: SurfaceKind): SurfaceCase {
  return SURFACE_CASES.find((surface) => surface.kind === kind) ?? SURFACE_CASES[0];
}

/** p = Cp * q. Positive is inward/downward; negative is suction/outward. */
export function surfacePressurePa(
  coefficient: number,
  densityKgM3: number,
  velocityMs: number,
): number {
  return coefficient * dynamicPressurePa(densityKgM3, velocityMs);
}

/**
 * Rectangular-channel hydraulic screen for a photovoltaic/thermal (PV/T)
 * panel channel.
 *
 * This is the same calculation that already exists in
 * swipswaps/solar-nostoc-cad-bridge, backend/main.py:
 *   https://github.com/swipswaps/solar-nostoc-cad-bridge
 * - hydraulic diameter: Dh = 4A/P
 * - Reynolds number: Re = U Dh / nu
 * - flow rate: Q = U * width * depth, converted to L/min
 * - regime: laminar below 2300, turbulent above
 * - plane Poiseuille maximum velocity: Umax = 1.5 * Umean for a wide channel
 *
 * That file cites: White, F. M. Fluid Mechanics, 8th ed., McGraw-Hill, 2016.
 * ISBN 978-0-07-339827-3.
 *
 * The thermal/electrical side of a hybrid panel is modelled separately in
 * swipswaps/LECDS-Configurator:
 *   https://github.com/swipswaps/LECDS-Configurator
 * Its README says: "Standard photovoltaic (PV) panels lose efficiency as they
 * heat up. By integrating a multi-layered evaporative cooling system directly
 * onto the back of the panel, we can maintain lower operating temperatures."
 *
 * This card is a hydraulic screen only. It does not predict PV efficiency,
 * thermal yield, or distillate output.
 */
export const WATER_NU_20C = 1.004e-6;
export const AIR_NU_20C = 1.5e-5;
export const LAMINAR_LIMIT = 2300;

export interface ChannelFlowInput {
  widthM: number;
  depthM: number;
  meanVelocityMs: number;
  kinematicViscosityM2S: number;
}

export interface ChannelFlowResult {
  hydraulicDiameterM: number;
  areaM2: number;
  wettedPerimeterM: number;
  reynoldsNumber: number;
  flowRateLpm: number;
  regime: 'laminar' | 'turbulent';
  maxVelocityMs: number;
}

export function channelFlow(input: ChannelFlowInput): ChannelFlowResult {
  const area = Math.max(0, input.widthM) * Math.max(0, input.depthM);
  const perimeter = 2 * (Math.max(0, input.widthM) + Math.max(0, input.depthM));
  const hydraulicDiameter = perimeter > 0 ? (4 * area) / perimeter : 0;
  const nu = input.kinematicViscosityM2S > 0 ? input.kinematicViscosityM2S : WATER_NU_20C;
  const reynolds = hydraulicDiameter > 0
    ? (input.meanVelocityMs * hydraulicDiameter) / nu
    : 0;
  return {
    hydraulicDiameterM: hydraulicDiameter,
    areaM2: area,
    wettedPerimeterM: perimeter,
    reynoldsNumber: reynolds,
    flowRateLpm: input.meanVelocityMs * area * 60000,
    regime: reynolds < LAMINAR_LIMIT ? 'laminar' : 'turbulent',
    maxVelocityMs: 1.5 * input.meanVelocityMs,
  };
}
