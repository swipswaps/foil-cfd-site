import { useState } from 'react';
import {
  SURFACE_CASES,
  dynamicPressurePa,
  getSurfaceCase,
  surfacePressurePa,
  type SurfaceKind,
} from '../lib/aeroCase';

interface Props {
  /** Free-stream speed in m/s from the lab header. */
  speed: number;
}

/**
 * Surface-pressure examples for flat roofs, walls, and Japanese-style curved
 * roofs in high wind.
 *
 * The card is intentionally about the SIGN of the pressure, because that is
 * where planning mistakes happen: a flat roof is usually suction/uplift, while
 * a steep or curved windward Japanese roof surface can become positive/inward.
 * Taniguchi (1942) measured −0.7 for a flat roof, +0.2 at 45°, and +0.4 at 60°
 * on the windward roof surface. The source and caveat are printed below the
 * numbers; see src/lib/aeroCase.ts for the verbatim Japanese quote and the
 * Ishizaki & Yoshikawa (1972) caution that curvature alone is not a guarantee.
 */
export function SurfacePressureCard({ speed }: Props) {
  const [kind, setKind] = useState<SurfaceKind>('flat-roof');
  const surface = getSurfaceCase(kind);
  const [coefficient, setCoefficient] = useState(surface.cp);

  const q = dynamicPressurePa(1.225, speed);
  const pressurePa = surfacePressurePa(coefficient, 1.225, speed);
  const inward = pressurePa >= 0;

  const changeKind = (next: SurfaceKind) => {
    const nextSurface = getSurfaceCase(next);
    setKind(next);
    setCoefficient(nextSurface.cp);
  };

  return (
    <section className="cfd-screening cfd-surface-pressure" aria-labelledby="cfd-surface-title">
      <div className="cfd-screening-head">
        <div>
          <h3 id="cfd-surface-title">Surface pressure · flat roof and wall</h3>
          <p className="cfd-screening-sub">
            Sign matters: a flat roof is usually suction/uplift; a steep Japanese
            curve can turn the windward surface into inward pressure.
          </p>
        </div>
        <span className={`cfd-screening-badge ${inward ? 'is-inward' : 'is-outward'}`}>
          {inward ? 'Inward pressure' : 'Suction / uplift'}
        </span>
      </div>

      <div className="cfd-screening-grid">
        <label className="cfd-screening-field">
          Surface example
          <select value={kind} onChange={(e) => changeKind(e.target.value as SurfaceKind)}>
            {SURFACE_CASES.map((option) => (
              <option key={option.kind} value={option.kind}>{option.label}</option>
            ))}
          </select>
        </label>

        <label className="cfd-screening-field">
          Pressure coefficient Cp
          <input
            type="number"
            step={0.01}
            value={coefficient}
            aria-label="Pressure coefficient Cp"
            onChange={(e) => setCoefficient(Number(e.target.value) || 0)}
          />
        </label>
      </div>

      <dl className="cfd-screening-result">
        <div><dt>Dynamic pressure q</dt><dd>{q.toFixed(1)} Pa</dd></div>
        <div><dt>Surface pressure p = Cp·q</dt><dd>{pressurePa.toFixed(0)} Pa</dd></div>
        <div><dt>Direction</dt><dd>{inward ? 'inward / downward' : 'outward / uplift'}</dd></div>
      </dl>

      <p className={`cfd-screening-note ${inward ? '' : 'is-review'}`}>
        {surface.note}
      </p>
      <p className="cfd-screening-cite">
        Source: {surface.source} Taniguchi (1942), DOI 10.3130/aijsaxxxx.26.0_73;
        Ishizaki &amp; Yoshikawa (1972), Kyoto University; ASCE/SEI 7-22,
        ISBN 978-0-7844-1578-8. Screening only; use the governing code and a
        wind-tunnel or validated CFD study for design.
      </p>
    </section>
  );
}
