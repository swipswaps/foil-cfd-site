import { useState } from 'react';
import {
  USE_CASES,
  needsCodeReview,
  screeningForces,
  standardsNote,
  getUseCasePreset,
  type GeometryKind,
} from '../lib/aeroCase';

interface Props {
  /** Free-stream speed in m/s from the lab header. */
  speed: number;
}

/**
 * A fast, honest screening estimate for bodies that are not airfoils.
 *
 * The card deliberately does not use the airfoil Cp pipeline: a building, solar
 * array, tent, or tree needs a force coefficient and a documented reference
 * area, not an upper/lower chordwise Cp curve. The math is the NASA lift/drag
 * form (see src/lib/aeroCase.ts for the primary-source quotes), and the note
 * states the standards boundary for each use case.
 */
export function ScreeningCard({ speed }: Props) {
  const [kind, setKind] = useState<GeometryKind>('foil');
  const preset = getUseCasePreset(kind);
  const [area, setArea] = useState(preset.defaultAreaM2);
  const [dragCoefficient, setDragCoefficient] = useState(preset.defaultDragCoefficient);
  const [liftCoefficient, setLiftCoefficient] = useState(preset.defaultLiftCoefficient ?? 0);

  const hasLift = kind === 'foil' || kind === 'hydrofoil';
  const result = screeningForces({
    densityKgM3: preset.densityKgM3,
    velocityMs: speed,
    referenceAreaM2: area,
    dragCoefficient,
    liftCoefficient: hasLift ? liftCoefficient : undefined,
  });

  const changeKind = (next: GeometryKind) => {
    const nextPreset = getUseCasePreset(next);
    setKind(next);
    setArea(nextPreset.defaultAreaM2);
    setDragCoefficient(nextPreset.defaultDragCoefficient);
    setLiftCoefficient(nextPreset.defaultLiftCoefficient ?? 0);
  };

  return (
    <section className="cfd-screening" aria-labelledby="cfd-screening-title">
      <div className="cfd-screening-head">
        <div>
          <h3 id="cfd-screening-title">Screening forces</h3>
          <p className="cfd-screening-sub">
            Quick lift/drag estimate for foils, buildings, solar arrays, tents, and vegetation.
          </p>
        </div>
        <span className="cfd-screening-badge">
          {needsCodeReview(kind) ? 'Screening · code review required' : 'Screening estimate'}
        </span>
      </div>

      <div className="cfd-screening-grid">
        <label className="cfd-screening-field">
          Use case
          <select value={kind} onChange={(e) => changeKind(e.target.value as GeometryKind)}>
            {USE_CASES.map((option) => (
              <option key={option.kind} value={option.kind}>{option.label}</option>
            ))}
          </select>
        </label>

        <label className="cfd-screening-field">
          Reference area (m²)
          <input
            type="number"
            min={0.01}
            step={0.1}
            value={area}
            aria-label="Reference area in square metres"
            onChange={(e) => setArea(Math.max(0.01, Number(e.target.value) || 0.01))}
          />
        </label>

        <label className="cfd-screening-field">
          Drag coefficient Cd
          <input
            type="number"
            min={0}
            step={0.01}
            value={dragCoefficient}
            aria-label="Drag coefficient"
            onChange={(e) => setDragCoefficient(Math.max(0, Number(e.target.value) || 0))}
          />
        </label>

        {hasLift && (
          <label className="cfd-screening-field">
            Lift coefficient Cl
            <input
              type="number"
              min={-5}
              step={0.01}
              value={liftCoefficient}
              aria-label="Lift coefficient"
              onChange={(e) => setLiftCoefficient(Number(e.target.value) || 0)}
            />
          </label>
        )}
      </div>

      <dl className="cfd-screening-result">
        <div><dt>Air/water density</dt><dd>{preset.densityKgM3} kg/m³</dd></div>
        <div><dt>Dynamic pressure q</dt><dd>{result.dynamicPressurePa.toFixed(1)} Pa</dd></div>
        <div><dt>Drag</dt><dd>{result.dragN.toFixed(0)} N</dd></div>
        {result.liftN !== null && <div><dt>Lift</dt><dd>{result.liftN.toFixed(0)} N</dd></div>}
        <div><dt>Reference area</dt><dd>{area} m²</dd></div>
        <div><dt>Reference area basis</dt><dd>{preset.areaBasis}</dd></div>
      </dl>

      <p className={`cfd-screening-note ${needsCodeReview(kind) ? 'is-review' : ''}`}>
        {standardsNote(kind)}
      </p>
      <p className="cfd-screening-cite">
        Lift/drag form: NASA Glenn. Building loads: ASCE/SEI 7-22. Vegetation:
        Cullen (2002). See the README for the full citations and the standards
        boundary.
      </p>
    </section>
  );
}
