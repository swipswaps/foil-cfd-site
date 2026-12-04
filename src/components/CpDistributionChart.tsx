import { SAMPLE_LOWER, SAMPLE_UPPER, type CpPoint } from '../lib/cp';

export type { CpPoint } from '../lib/cp';

interface Props {
  upper?: CpPoint[];
  lower?: CpPoint[];
  title?: string;
  station?: number;
}

const W = 640;
const H = 360;
const M = { l: 55, r: 20, t: 40, b: 50 };
const INNER_W = W - M.l - M.r;
const INNER_H = H - M.t - M.b;

function linePath(
  points: CpPoint[],
  mapX: (x: number) => number,
  mapY: (cp: number) => number,
): string {
  return points
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${mapX(p.x).toFixed(1)},${mapY(p.cp).toFixed(1)}`)
    .join(' ');
}

/**
 * A chordwise pressure-coefficient distribution (Cp vs x/c), drawn as a small
 * inline SVG. It replaces Plotly for this one chart: the data is a few dozen
 * points, so a full charting library was most of the lab's JavaScript budget.
 */
export function CpDistributionChart({
  upper = SAMPLE_UPPER,
  lower = SAMPLE_LOWER,
  title = 'Pressure coefficient distribution (Cp vs x/c)',
  station,
}: Props) {
  const upperPoints = upper.length > 0 ? upper : SAMPLE_UPPER;
  const lowerPoints = lower.length > 0 ? lower : SAMPLE_LOWER;
  const all = [...upperPoints, ...lowerPoints];
  const xs = all.map((p) => p.x);
  const cps = all.map((p) => p.cp);
  const xMin = Math.min(0, ...xs);
  const xMax = Math.max(1, ...xs);
  const cpMin = Math.min(...cps);
  const cpMax = Math.max(...cps);
  const pad = (cpMax - cpMin) * 0.08 || 0.2;
  const yMin = cpMin - pad;
  const yMax = cpMax + pad;

  const mapX = (x: number) =>
    M.l + (xMin === xMax ? 0.5 : (x - xMin) / (xMax - xMin)) * INNER_W;
  const mapY = (cp: number) =>
    M.t + (yMin === yMax ? 0.5 : (cp - yMin) / (yMax - yMin)) * INNER_H;

  const xTicks = [0, 0.25, 0.5, 0.75, 1].filter((x) => x >= xMin && x <= xMax);
  const yTicks = Array.from({ length: 5 }, (_, i) => yMin + ((yMax - yMin) * i) / 4);
  const stationX =
    typeof station === 'number' && Number.isFinite(station) ? mapX(station) : null;

  return (
    <section className="cfd-chart">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`${title}. Upper and lower surface pressure coefficient against chord position.`}
      >
        <text x={M.l} y={22} fill="#E2F4FF" fontSize="13" fontWeight="600">
          {title}
        </text>

        {yTicks.map((cp, i) => (
          <g key={`y-${i}`}>
            <line x1={M.l} x2={W - M.r} y1={mapY(cp)} y2={mapY(cp)} stroke="#1E3A4A" />
            <text x={M.l - 8} y={mapY(cp) + 4} fill="#9FC4D8" fontSize="10" textAnchor="end">
              {cp.toFixed(2)}
            </text>
          </g>
        ))}
        {xTicks.map((x) => (
          <g key={`x-${x}`}>
            <line x1={mapX(x)} x2={mapX(x)} y1={M.t} y2={H - M.b} stroke="#122B3A" />
            <text x={mapX(x)} y={H - M.b + 16} fill="#9FC4D8" fontSize="10" textAnchor="middle">
              {x.toFixed(2)}
            </text>
          </g>
        ))}

        {stationX != null && (
          <line
            data-trace="Probe station"
            x1={stationX}
            x2={stationX}
            y1={M.t}
            y2={H - M.b}
            stroke="#38BDF8"
            strokeWidth="1.5"
            strokeDasharray="4 4"
          />
        )}

        <path
          data-trace="Upper"
          data-points={upperPoints.length}
          d={linePath(upperPoints, mapX, mapY)}
          fill="none"
          stroke="#5BC0EB"
          strokeWidth="2.5"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        <path
          data-trace="Lower"
          data-points={lowerPoints.length}
          d={linePath(lowerPoints, mapX, mapY)}
          fill="none"
          stroke="#F4A261"
          strokeWidth="2.5"
          strokeLinejoin="round"
          strokeLinecap="round"
        />

        <line x1={M.l} x2={W - M.r} y1={H - M.b} y2={H - M.b} stroke="#5E8FA8" />
        <line x1={M.l} x2={M.l} y1={M.t} y2={H - M.b} stroke="#5E8FA8" />
        <text x={W / 2} y={H - 8} fill="#9FC4D8" fontSize="11" textAnchor="middle">
          x/c
        </text>
        <text x={14} y={H / 2} fill="#9FC4D8" fontSize="11" textAnchor="middle" transform={`rotate(-90 14 ${H / 2})`}>
          Cp
        </text>

        <g transform={`translate(${W - M.r - 118} ${M.t - 12})`}>
          <line x1="0" x2="18" y1="0" y2="0" stroke="#5BC0EB" strokeWidth="2.5" />
          <text x="24" y="4" fill="#C9DDE8" fontSize="11">Upper</text>
          <line x1="70" x2="88" y1="0" y2="0" stroke="#F4A261" strokeWidth="2.5" />
          <text x="94" y="4" fill="#C9DDE8" fontSize="11">Lower</text>
        </g>
      </svg>
    </section>
  );
}
