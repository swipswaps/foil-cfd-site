import { useState } from 'react';
import {
  AIR_NU_20C,
  LAMINAR_LIMIT,
  WATER_NU_20C,
  channelFlow,
} from '../lib/aeroCase';

/**
 * PV/T panel-channel hydraulic screen.
 *
 * This is intentionally not a thermal or electrical model. It ports the
 * channel-flow check from swipswaps/solar-nostoc-cad-bridge so a PV/T planner
 * can answer the first hydraulic question: what is the hydraulic diameter,
 * Reynolds number, flow rate, and flow regime for this channel?
 *
 * The thermal/electric cogeneration model lives in
 * swipswaps/LECDS-Configurator. That README says:
 *   "Standard photovoltaic (PV) panels lose efficiency as they heat up. By
 *    integrating a multi-layered evaporative cooling system directly onto the
 *    back of the panel, we can maintain lower operating temperatures."
 *
 * Citation for the hydraulic formulas:
 *   White, F. M. Fluid Mechanics, 8th ed., McGraw-Hill, 2016.
 *   ISBN 978-0-07-339827-3.
 */
export function PanelFlowCard() {
  const [widthM, setWidthM] = useState(0.5);
  const [depthM, setDepthM] = useState(0.005);
  const [velocityMs, setVelocityMs] = useState(0.2);
  const [fluid, setFluid] = useState<'water' | 'air'>('water');

  const nu = fluid === 'water' ? WATER_NU_20C : AIR_NU_20C;
  const result = channelFlow({
    widthM,
    depthM,
    meanVelocityMs: velocityMs,
    kinematicViscosityM2S: nu,
  });

  return (
    <section className="cfd-screening cfd-panel-flow" aria-labelledby="cfd-panel-flow-title">
      <div className="cfd-screening-head">
        <div>
          <h3 id="cfd-panel-flow-title">PV/T panel channel · hydraulic screen</h3>
          <p className="cfd-screening-sub">
            First-pass channel flow for a hybrid solar thermal/electric panel.
            It reports geometry and regime; it does not predict electrical or
            thermal efficiency.
          </p>
        </div>
        <span className={`cfd-screening-badge ${result.regime === 'laminar' ? 'is-inward' : 'is-outward'}`}>
          {result.regime === 'laminar' ? 'Laminar' : 'Turbulent'}
        </span>
      </div>

      <div className="cfd-screening-grid">
        <label className="cfd-screening-field">
          Working fluid
          <select value={fluid} onChange={(e) => setFluid(e.target.value as 'water' | 'air')}>
            <option value="water">Water · ν = {WATER_NU_20C} m²/s</option>
            <option value="air">Air · ν = {AIR_NU_20C} m²/s</option>
          </select>
        </label>

        <label className="cfd-screening-field">
          Channel width (m)
          <input
            type="number"
            min={0.001}
            step={0.01}
            value={widthM}
            aria-label="Panel channel width in metres"
            onChange={(e) => setWidthM(Math.max(0.001, Number(e.target.value) || 0.001))}
          />
        </label>

        <label className="cfd-screening-field">
          Channel depth (m)
          <input
            type="number"
            min={0.0001}
            step={0.0005}
            value={depthM}
            aria-label="Panel channel depth in metres"
            onChange={(e) => setDepthM(Math.max(0.0001, Number(e.target.value) || 0.0001))}
          />
        </label>

        <label className="cfd-screening-field">
          Mean velocity (m/s)
          <input
            type="number"
            min={0.0001}
            step={0.01}
            value={velocityMs}
            aria-label="Panel channel mean velocity in metres per second"
            onChange={(e) => setVelocityMs(Math.max(0.0001, Number(e.target.value) || 0.0001))}
          />
        </label>
      </div>

      <dl className="cfd-screening-result">
        <div><dt>Hydraulic diameter</dt><dd>{result.hydraulicDiameterM.toFixed(5)} m</dd></div>
        <div><dt>Reynolds number</dt><dd>{result.reynoldsNumber.toFixed(0)}</dd></div>
        <div><dt>Flow rate</dt><dd>{result.flowRateLpm.toFixed(2)} L/min</dd></div>
        <div><dt>Poiseuille Umax</dt><dd>{result.maxVelocityMs.toFixed(3)} m/s</dd></div>
        <div><dt>Regime limit</dt><dd>{LAMINAR_LIMIT} (laminar below)</dd></div>
      </dl>

      <p className="cfd-screening-note">
        Hydraulic screen only. For thermal/electric cogeneration, use the LECDS
        model; for OpenFOAM export, use the Solar Nostoc case builder. Both are
        separate swipswaps repositories.
      </p>
      <p className="cfd-screening-cite">
        Reused from swipswaps/solar-nostoc-cad-bridge (hydraulic diameter,
        Reynolds number, flow rate, Poiseuille profile). Thermal context:
        swipswaps/LECDS-Configurator. Formula citation: White, F. M., Fluid
        Mechanics, 8th ed., McGraw-Hill, 2016, ISBN 978-0-07-339827-3.
      </p>
    </section>
  );
}
