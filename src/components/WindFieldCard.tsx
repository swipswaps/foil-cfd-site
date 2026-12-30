import { useState } from 'react';
import {
  demoWindField,
  parseWindField,
  planSamples,
  rotorRpm,
  type WindField,
} from '../lib/windField';

/**
 * Wind-field / rotor visualization.
 *
 * The parachute-cfd-game repository plans "real-time wind conditions
 * visualized as 3D rotating wind rotors ... over the actual terrain" and its
 * wind_field.gd already loads a CFD JSON grid with trilinear interpolation.
 * Its rotor_visualizer.gd is empty, so this card supplies the missing
 * visualization in the browser: a plan-view vector field with rotor markers
 * and RPM from the tip-speed ratio.
 *
 * Source: https://github.com/swipswaps/parachute-cfd-game
 * Interpolation source: Bourke (1999), "Interpolation methods", via the
 * GDScript comments in godot_project/scripts/wind_field.gd.
 *
 * This is a portable screening view. It does not run the Godot game, terrain,
 * or the full 3D rotor animation.
 */

const COLORS = ['#38bdf8', '#22d3ee', '#34d399', '#fbbf24', '#fb923c', '#f87171'];

function colorFor(speed: number, maxSpeed: number): string {
  const ratio = maxSpeed > 0 ? Math.min(1, speed / maxSpeed) : 0;
  return COLORS[Math.min(COLORS.length - 1, Math.floor(ratio * COLORS.length))];
}

export function WindFieldCard() {
  const [field, setField] = useState<WindField>(() => demoWindField());
  const [sourceName, setSourceName] = useState('Demo field · parachute-cfd-game schema');
  const [error, setError] = useState<string | null>(null);
  const [radius, setRadius] = useState(1);
  const [tsr, setTsr] = useState(4);

  const samples = planSamples(field, 9, 9);
  const maxSpeed = Math.max(0.001, ...samples.map((sample) => sample.speed));
  const meanSpeed = samples.reduce((sum, sample) => sum + sample.speed, 0) / Math.max(1, samples.length);
  const rotors = [...samples].sort((a, b) => b.speed - a.speed).slice(0, 3);
  const [nx, ny, nz] = field.metadata.dimensions;
  const { x: bx, y: by } = field.metadata.bounds;

  const plot = { left: 24, top: 42, width: 372, height: 200 };
  const sx = (x: number) => plot.left + ((x - bx[0]) / Math.max(1, bx[1] - bx[0])) * plot.width;
  const sy = (y: number) => plot.top + plot.height - ((y - by[0]) / Math.max(1, by[1] - by[0])) * plot.height;

  const loadFile = async (file: File) => {
    setError(null);
    try {
      if (file.size > 5 * 1024 * 1024) {
        throw new Error('Wind field JSON is too large (max 5 MB).');
      }
      const parsed = parseWindField(JSON.parse(await file.text()));
      setField(parsed);
      setSourceName(`${file.name} · ${parsed.metadata.dimensions.join('×')} grid`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not parse wind_field.json');
    }
  };

  return (
    <section className="cfd-screening cfd-wind-field" aria-labelledby="cfd-wind-field-title">
      <div className="cfd-screening-head">
        <div>
          <h3 id="cfd-wind-field-title">Wind field · rotor visualization</h3>
          <p className="cfd-screening-sub">
            Top-down CFD vector field with rotor markers and RPM. Uses the
            wind_field.json schema and trilinear interpolation planned for
            parachute-cfd-game.
          </p>
        </div>
        <span className="cfd-screening-badge">{sourceName}</span>
      </div>

      <div className="cfd-screening-grid">
        <label className="cfd-screening-field">
          Load wind_field.json
          <input
            type="file"
            accept="application/json,.json"
            aria-label="Load wind field JSON"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void loadFile(file);
              e.target.value = '';
            }}
          />
        </label>
        <label className="cfd-screening-field">
          Rotor radius (m)
          <input
            type="number"
            min={0.05}
            step={0.05}
            value={radius}
            aria-label="Rotor radius in metres"
            onChange={(e) => setRadius(Math.max(0.05, Number(e.target.value) || 0.05))}
          />
        </label>
        <label className="cfd-screening-field">
          Tip-speed ratio λ
          <input
            type="number"
            min={0}
            step={0.1}
            value={tsr}
            aria-label="Rotor tip-speed ratio"
            onChange={(e) => setTsr(Math.max(0, Number(e.target.value) || 0))}
          />
        </label>
      </div>

      <svg
        className="cfd-wind-field-svg"
        viewBox="0 0 420 290"
        role="img"
        aria-label={`Top-down wind field with ${rotors.length} rotor markers`}
      >
        <rect x="0" y="0" width="420" height="290" fill="#06121a" rx="8" />
        <text x="24" y="18" fill="#94c3df" fontSize="10">Plan view · arrows show local wind</text>
        {samples.map((sample, index) => {
          const x = sx(sample.pos[0]);
          const y = sy(sample.pos[1]);
          const length = 8 + (sample.speed / maxSpeed) * 14;
          const angle = Math.atan2(-sample.vel[1], sample.vel[0]);
          const tipX = x + Math.cos(angle) * length;
          const tipY = y + Math.sin(angle) * length;
          return (
            <g key={`${sample.pos[0]}-${sample.pos[1]}-${index}`}>
              <line x1={x} y1={y} x2={tipX} y2={tipY} stroke={colorFor(sample.speed, maxSpeed)} strokeWidth="1.6" />
              <circle cx={tipX} cy={tipY} r="1.8" fill={colorFor(sample.speed, maxSpeed)} />
            </g>
          );
        })}
        {rotors.map((sample, index) => {
          const x = sx(sample.pos[0]);
          const y = sy(sample.pos[1]);
          const rpm = rotorRpm(sample.speed, radius, tsr);
          const flipLabel = x > plot.left + plot.width * 0.65;
          const labelX = flipLabel ? x - 12 : x + 12;
          const nearTop = y < plot.top + 24;
          const nearBottom = y > plot.top + plot.height - 20;
          const labelY = nearTop ? y + 16 : nearBottom ? y - 12 : y + 4;
          return (
            <g key={`rotor-${index}`}>
              <circle cx={x} cy={y} r="9" fill="none" stroke="#e2f4ff" strokeWidth="1.5" />
              <line x1={x - 7} y1={y} x2={x + 7} y2={y} stroke="#e2f4ff" strokeWidth="1" />
              <line x1={x} y1={y - 7} x2={x} y2={y + 7} stroke="#e2f4ff" strokeWidth="1" />
              <text
                x={labelX}
                y={labelY}
                textAnchor={flipLabel ? 'end' : 'start'}
                fill="#e2f4ff"
                fontSize="9"
              >
                R{index + 1} {rpm.toFixed(0)} rpm
              </text>
            </g>
          );
        })}
        <text x={plot.left} y={plot.top + plot.height + 18} fill="#5e8fa8" fontSize="9">{bx[0]} m</text>
        <text x={plot.left + plot.width} y={plot.top + plot.height + 18} fill="#5e8fa8" fontSize="9" textAnchor="end">{bx[1]} m</text>
      </svg>

      <dl className="cfd-screening-result">
        <div><dt>Grid</dt><dd>{nx} × {ny} × {nz}</dd></div>
        <div><dt>Mean speed</dt><dd>{meanSpeed.toFixed(2)} m/s</dd></div>
        <div><dt>Max speed</dt><dd>{maxSpeed.toFixed(2)} m/s</dd></div>
        <div><dt>Top rotor</dt><dd>{rotorRpm(rotors[0].speed, radius, tsr).toFixed(0)} rpm</dd></div>
        <div><dt>Rotor positions</dt><dd>{rotors.length} shown</dd></div>
      </dl>

      {error && <p className="upload-error">{error}</p>}
      <p className="cfd-screening-cite">
        Source: swipswaps/parachute-cfd-game · wind_field.gd schema and Bourke
        (1999) trilinear interpolation. Rotor RPM uses λ = ΩR/U. Screening only;
        the game’s terrain and full 3D rotor animation remain separate.
      </p>
    </section>
  );
}
