import type { JobAnalysis } from '../lib/analysis';

interface Props {
  analysis?: JobAnalysis | null;
}

function fmt(value: number | null | undefined, digits: number): string | null {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toFixed(digits)
    : null;
}

/**
 * Force output from a completed solver job.
 *
 * The card appears only when the backend found postProcessing/forces (or
 * postProcessing/forceCoeffs) data. It shows the reference area next to any
 * coefficient, because NASA warns that a drag coefficient is only comparable
 * when its area is known. It never claims code compliance.
 */
export function SolverForcesCard({ analysis }: Props) {
  if (!analysis) return null;
  const forces = analysis.forces;
  const coefs = analysis.force_coefficients;
  if (!forces && !coefs) return null;

  const cd = fmt(coefs?.Cd ?? forces?.drag_coefficient, 3);
  const cl = fmt(coefs?.Cl ?? forces?.lift_coefficient, 3);
  const cm = fmt(coefs?.Cm, 3);
  const drag = fmt(forces?.drag_n, 1);
  const lift = fmt(forces?.lift_n, 1);
  const q = fmt(forces?.dynamic_pressure_pa, 1);
  const area = fmt(forces?.reference_area_m2, 2);
  const source = coefs?.source ?? forces?.source ?? 'OpenFOAM';

  return (
    <section className="cfd-screening" aria-labelledby="cfd-forces-title">
      <div className="cfd-screening-head">
        <div>
          <h3 id="cfd-forces-title">Solver forces</h3>
          <p className="cfd-screening-sub">
            OpenFOAM force output for the completed job ({source}).
          </p>
        </div>
        <span className="cfd-screening-badge">Solver · not a code-compliant design</span>
      </div>

      <dl className="cfd-screening-result">
        {cd !== null && <div><dt>Drag coefficient Cd</dt><dd>{cd}</dd></div>}
        {cl !== null && <div><dt>Lift coefficient Cl</dt><dd>{cl}</dd></div>}
        {cm !== null && <div><dt>Moment coefficient Cm</dt><dd>{cm}</dd></div>}
        {drag !== null && <div><dt>Drag force</dt><dd>{drag} N</dd></div>}
        {lift !== null && <div><dt>Lift force</dt><dd>{lift} N</dd></div>}
        {q !== null && <div><dt>Dynamic pressure q</dt><dd>{q} Pa</dd></div>}
        {area !== null && <div><dt>Reference area</dt><dd>{area} m²</dd></div>}
      </dl>

      <p className="cfd-screening-note is-review">
        Coefficients use the case reference area shown above. A bare Cd from
        another source may use a different area. This is screening evidence, not
        an ASCE/SEI 7-22 design load or a licensed-engineer result.
      </p>
    </section>
  );
}
