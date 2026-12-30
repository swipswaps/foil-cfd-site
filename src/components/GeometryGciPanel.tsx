import { useEffect, useRef, useState } from 'react';
import { backendFetch } from '../lib/backendFetch';
import { inspectGeometry, type GeometryManifest } from '../lib/geometryInspect';

interface DefaultStudy {
  speed_ms: number;
  aoa_deg: number;
  water_temp_c: number;
  salinity_psu: number;
  iterations?: number;
}

interface GciFieldShape {
  status?: string;
  order?: number;
  gci_fine_percent?: number;
  extrapolated?: number;
  asymptotic_ratio?: number | null;
  warning?: string | null;
}

interface GciLevelShape {
  level: number;
  cells: number;
  h_m?: number;
  cd: number;
  cl: number;
  mesh_ok?: boolean;
  y_plus?: { body_min?: number; body_max?: number; body_avg?: number } | null;
  elapsed_s?: number;
}

interface GeometryGciResult {
  status: string;
  synthetic?: boolean;
  mesh_mode?: string;
  method?: string;
  note?: string;
  source?: {
    filename?: string;
    format?: string;
    units?: string;
    sha256?: string;
    watertight?: boolean;
    orientation?: string;
    components?: number;
    dimensions_m?: number[];
    volume_m3?: number;
  };
  reference_values?: {
    reference_length_m?: number;
    reference_area_m2?: number;
    speed_ms?: number;
    aoa_deg?: number;
    reference_values_source?: string;
    derived_fields?: string[];
    defaulted_fields?: string[];
    warnings?: string[];
  };
  provenance?: { verified?: boolean; label?: string; source_sha256?: string };
  levels?: GciLevelShape[];
  gci?: { cd?: GciFieldShape; cl?: GciFieldShape };
  gate_failures?: string[];
  h_ratios?: { ok?: boolean; r21?: number; r32?: number };
  limitations?: string[];
  error?: string;
}

interface JobShape {
  job_id: string;
  status: string;
  error?: string | null;
  synthetic?: boolean;
  kind?: string;
  mesh_mode?: string;
  progress?: { level?: number; tool?: string; phase?: string; message?: string } | null;
  events?: Array<{ at?: string; message?: string; level?: string; phase?: string; status?: string }>;
  source?: GeometryGciResult['source'];
  reference_values?: GeometryGciResult['reference_values'];
  result?: GeometryGciResult | null;
  levels?: GciLevelShape[];
}

interface Props {
  backendOrigin: string | null;
  backendOnline: boolean;
  solverAvailable?: boolean;
  defaultStudy: DefaultStudy;
}

function formatSha(sha?: string): string {
  if (!sha) return '—';
  return `${sha.slice(0, 16)}…`;
}

export function GeometryGciPanel({ backendOrigin, backendOnline, solverAvailable, defaultStudy }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [units, setUnits] = useState('m');
  const [manifest, setManifest] = useState<GeometryManifest | null>(null);
  const [inspectError, setInspectError] = useState<string | null>(null);
  const [inspecting, setInspecting] = useState(false);
  const [referenceLength, setReferenceLength] = useState('');
  const [referenceArea, setReferenceArea] = useState('');
  const [momentCenter, setMomentCenter] = useState('');
  const [liftDir, setLiftDir] = useState('');
  const [dragDir, setDragDir] = useState('');
  const [pitchAxis, setPitchAxis] = useState('');
  const [speedMs, setSpeedMs] = useState(String(defaultStudy.speed_ms));
  const [aoaDeg, setAoaDeg] = useState(String(defaultStudy.aoa_deg));
  const [waterTempC, setWaterTempC] = useState(String(defaultStudy.water_temp_c));
  const [salinityPsu, setSalinityPsu] = useState(String(defaultStudy.salinity_psu));
  const [iterations, setIterations] = useState(String(defaultStudy.iterations ?? 200));
  const [turbulence, setTurbulence] = useState('kOmegaSST');
  const [wallLayers, setWallLayers] = useState(false);
  const [refinementBoxLevel, setRefinementBoxLevel] = useState('0');
  const [surfaceFeatures, setSurfaceFeatures] = useState(true);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);
  const [events, setEvents] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<GeometryGciResult | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const pollToken = useRef(0);
  const inspectToken = useRef(0);

  useEffect(() => () => { pollToken.current += 1; inspectToken.current += 1; }, []);

  const runInspect = async (selected: File | null, selectedUnits: string) => {
    const token = ++inspectToken.current;
    setManifest(null);
    setInspectError(null);
    if (!selected) {
      setInspecting(false);
      return;
    }
    if (!backendOrigin) {
      setInspectError('Connect a backend to validate the uploaded geometry.');
      setInspecting(false);
      return;
    }
    setInspecting(true);
    try {
      const data = await inspectGeometry(selected, backendOrigin, selectedUnits);
      if (inspectToken.current !== token) return;
      setManifest(data);
    } catch (err) {
      if (inspectToken.current !== token) return;
      setInspectError(err instanceof Error ? err.message : 'Geometry inspection failed.');
    } finally {
      if (inspectToken.current === token) setInspecting(false);
    }
  };

  const clearRunState = () => {
    pollToken.current += 1;
    setRunning(false);
    setResult(null);
    setJobId(null);
    setError(null);
    setProgress(null);
    setEvents([]);
  };

  const onFile = (selected: File | null) => {
    clearRunState();
    setFile(selected);
    runInspect(selected, units);
  };

  const onUnits = (value: string) => {
    clearRunState();
    setUnits(value);
    if (file) runInspect(file, value);
  };

  const derivedPlaceholders = (() => {
    if (!manifest?.dimensions_m || manifest.dimensions_m.length !== 3) {
      return { length: 'auto from bounds', area: 'auto from bounds', moment: 'auto from bounds' };
    }
    const [dx, dy, dz] = manifest.dimensions_m;
    const area = Math.max(dx * dy, dx * dz, dy * dz);
    const scale = manifest.scale_to_m ?? 1;
    const bounds = manifest.bounds;
    const moment = bounds
      ? [0, 1, 2].map((i) => ((bounds.min[i] + bounds.max[i]) * 0.5 * scale).toPrecision(6)).join(' ')
      : 'auto from bounds';
    return {
      length: dx.toPrecision(6),
      area: area.toPrecision(6),
      moment,
    };
  })();

  const geometryInvalid = Boolean(
    manifest && (
      !manifest.watertight
      || manifest.orientation === 'negative'
      || manifest.orientation === 'zero'
      || (manifest.components ?? 1) !== 1
    )
  );
  const canRun = !running && backendOnline && Boolean(file) && !inspecting && !inspectError && Boolean(manifest) && !geometryInvalid;

  const runGeometryGci = async () => {
    if (!file) {
      setError('Choose a closed STL or OBJ file first.');
      return;
    }
    if (!backendOrigin) {
      setError('Connect a local or remote backend before running an arbitrary-geometry GCI.');
      return;
    }
    if (inspecting) {
      setError('Wait for geometry validation to finish.');
      return;
    }
    if (inspectError || !manifest) {
      setError('Fix the geometry inspection error before running GCI.');
      return;
    }
    if (geometryInvalid) {
      setError('Geometry must be one closed, outward-oriented component before running GCI.');
      return;
    }
    const token = ++pollToken.current;
    setRunning(true);
    setError(null);
    setProgress('Uploading geometry…');
    setEvents([]);
    setResult(null);
    try {
      const form = new FormData();
      form.append('file', file, file.name);
      form.append('units', units);
      const values: Array<[string, string]> = [
        ['reference_length_m', referenceLength],
        ['reference_area_m2', referenceArea],
        ['moment_center_m', momentCenter],
        ['lift_dir', liftDir],
        ['drag_dir', dragDir],
        ['pitch_axis', pitchAxis],
        ['speed_ms', speedMs],
        ['aoa_deg', aoaDeg],
        ['water_temp_c', waterTempC],
        ['salinity_psu', salinityPsu],
        ['iterations', iterations],
        ['turbulence', turbulence],
        ['wall_layers', wallLayers ? 'true' : 'false'],
        ['refinement_box_level', refinementBoxLevel],
        ['surface_features', surfaceFeatures ? 'true' : 'false'],
      ];
      for (const [key, value] of values) {
        if (value.trim() !== '') form.append(key, value.trim());
      }
      const started = await backendFetch(`${backendOrigin.replace(/\/+$/, '')}/api/geometry/gci`, {
        method: 'POST',
        body: form,
      });
      const startBody = await started.json().catch(() => ({}));
      if (!started.ok) {
        throw new Error(startBody.detail || `HTTP ${started.status}`);
      }
      const jobId = startBody.job_id as string;
      if (!jobId) throw new Error('Backend did not return a job id.');
      setJobId(jobId);
      setProgress('Queued on backend…');
      for (let attempt = 0; attempt < 3600; attempt += 1) {
        if (pollToken.current !== token) return;
        const res = await backendFetch(`${backendOrigin.replace(/\/+$/, '')}/api/jobs/${jobId}`);
        const job = (await res.json().catch(() => ({}))) as JobShape;
        if (!res.ok) throw new Error((job as { detail?: string }).detail || `HTTP ${res.status}`);
        const recent = (job.events ?? []).slice(-4).map((event) => event.message || '').filter(Boolean);
        setEvents(recent);
        if (job.progress?.message) {
          setProgress(job.progress.message);
        } else if (job.status === 'queued') {
          setProgress('Queued on backend…');
        }
        if (job.status === 'completed' || job.status === 'failed') {
          const finalResult = job.result || (job as unknown as GeometryGciResult);
          setResult(finalResult);
          setProgress(finalResult?.status === 'failed' ? 'Run failed.' : `Finished: ${finalResult?.status ?? job.status}`);
          if (job.status === 'failed' && !finalResult?.error) {
            setError(job.error || 'Geometry GCI job failed.');
          }
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      throw new Error('Timed out waiting for the geometry GCI job.');
    } catch (err) {
      if (pollToken.current === token) {
        setError(err instanceof Error ? err.message : 'Geometry GCI failed.');
        setProgress(null);
      }
    } finally {
      if (pollToken.current === token) setRunning(false);
    }
  };

  const cdGci = result?.gci?.cd;
  const clGci = result?.gci?.cl;
  const levels = result?.levels ?? [];
  const provenance = result?.provenance;
  const reference = result?.reference_values;
  const derived = reference?.derived_fields ?? [];
  const defaulted = reference?.defaulted_fields ?? [];

  return (
    <div className="hydro-stl-gci-panel" style={{ background: '#061320', border: '1px solid #16324F', borderRadius: '8px', padding: '0.9rem 1rem', display: 'grid', gap: '0.7rem' }}>
      <div>
        <h3 style={{ margin: '0 0 0.3rem', fontSize: '0.98rem', color: '#7DD3FC' }}>Arbitrary STL/OBJ 3D GCI (snappyHexMesh)</h3>
        <p style={{ margin: 0, fontSize: '0.84rem', color: '#B8D8E6' }}>
          Upload a closed STL or OBJ, supply or derive reference values, then run a three-level 3D
          snappyHexMesh GCI on the asynchronous job queue. Verification provenance is shown; uploads
          stay <strong>screening / unverified geometry</strong> unless they match a recorded fixture SHA-256.
        </p>
      </div>
      <div style={{ display: 'grid', gap: '0.5rem', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
        <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
          <span>Geometry file (STL or OBJ)</span>
          <input
            type="file"
            accept=".stl,.obj"
            aria-label="Geometry file (STL or OBJ)"
            disabled={running}
            onChange={(event) => onFile(event.target.files?.[0] ?? null)}
            style={{ background: '#0B2035', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.35rem' }}
          />
        </label>
        <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
          <span>Units</span>
          <select
            aria-label="Geometry units"
            value={units}
            disabled={running}
            onChange={(event) => onUnits(event.target.value)}
            style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem' }}
          >
            {['m', 'cm', 'mm', 'in', 'ft'].map((unit) => <option key={unit} value={unit}>{unit}</option>)}
          </select>
        </label>
        <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
          <span>Turbulence model</span>
          <select
            aria-label="Geometry GCI turbulence model"
            value={turbulence}
            disabled={running}
            onChange={(event) => setTurbulence(event.target.value)}
            style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem' }}
          >
            <option value="kOmegaSST">kOmegaSST</option>
            <option value="kEpsilon">kEpsilon</option>
            <option value="laminar">laminar (low-Re)</option>
          </select>
        </label>
        <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', color: '#B8D8E6', paddingTop: '1.2rem' }}>
          <input type="checkbox" checked={wallLayers} disabled={running} onChange={(event) => setWallLayers(event.target.checked)} />
          <span>Wall layers (default off)</span>
        </label>
        <label style={{ display: 'grid', gap: '0.25rem', fontSize: '0.8rem', color: '#B8D8E6' }}>
          <span>Body refinement box level (0–6)</span>
          <input
            type="number"
            min={0}
            max={6}
            step={1}
            aria-label="Body refinement box level"
            value={refinementBoxLevel}
            disabled={running}
            onChange={(event) => setRefinementBoxLevel(event.target.value)}
            style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.4rem' }}
          />
        </label>
        <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', color: '#B8D8E6', paddingTop: '1.2rem' }}>
          <input type="checkbox" checked={surfaceFeatures} disabled={running} onChange={(event) => setSurfaceFeatures(event.target.checked)} />
          <span>Extract sharp surface features</span>
        </label>
      </div>

      {inspecting && <div role="status" style={{ fontSize: '0.8rem', color: '#93C5FD' }}>Inspecting geometry…</div>}
      {inspectError && <div role="alert" style={{ fontSize: '0.82rem', color: '#FDBA74' }}>{inspectError}</div>}
      {manifest && (
        <div
          className={`geometry-gci-provenance ${manifest.watertight && manifest.orientation === 'positive' && (manifest.components ?? 1) === 1 ? 'ok' : 'warn'}`}
          role="status"
          style={{ fontSize: '0.82rem', color: manifest.watertight ? '#6EE7B7' : '#FDE047', background: '#081A2C', border: '1px solid #16324F', borderRadius: '6px', padding: '0.55rem 0.65rem' }}
        >
          <strong>{manifest.watertight ? 'Watertight' : 'Not watertight'}</strong> · {manifest.triangles} triangles ·
          {' '}{manifest.components ?? 1} component{(manifest.components ?? 1) === 1 ? '' : 's'} ·
          {' '}orientation {manifest.orientation ?? 'unknown'} · units {manifest.units} ·
          {' '}sha256 <code>{formatSha(manifest.source.sha256)}</code>
          {manifest.warnings.filter((w) => !w.startsWith('units unknown')).map((warning) => (
            <div key={warning} style={{ color: '#FDE047' }}>{warning}</div>
          ))}
          {geometryInvalid && (
            <div role="alert" style={{ color: '#FDBA74', marginTop: '0.3rem' }}>
              Geometry must be one closed, outward-oriented component before running GCI; fix the source in CAD and re-upload.
            </div>
          )}
        </div>
      )}

      <div style={{ display: 'grid', gap: '0.5rem', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))' }}>
        {([
          ['Reference length (m)', referenceLength, setReferenceLength, derivedPlaceholders.length],
          ['Reference area (m²)', referenceArea, setReferenceArea, derivedPlaceholders.area],
          ['Moment center (x y z)', momentCenter, setMomentCenter, derivedPlaceholders.moment],
          ['Lift direction', liftDir, setLiftDir, '0 0 1'],
          ['Drag direction', dragDir, setDragDir, '1 0 0'],
          ['Pitch axis', pitchAxis, setPitchAxis, '0 1 0'],
          ['Speed (m/s)', speedMs, setSpeedMs, String(defaultStudy.speed_ms)],
          ['Angle of attack (deg)', aoaDeg, setAoaDeg, String(defaultStudy.aoa_deg)],
          ['Water temp (°C)', waterTempC, setWaterTempC, String(defaultStudy.water_temp_c)],
          ['Salinity (PSU)', salinityPsu, setSalinityPsu, String(defaultStudy.salinity_psu)],
          ['Iterations', iterations, setIterations, String(defaultStudy.iterations ?? 200)],
        ] as Array<[string, string, (value: string) => void, string]>).map(([label, value, setter, placeholder]) => (
          <label key={label} style={{ display: 'grid', gap: '0.25rem', fontSize: '0.78rem', color: '#B8D8E6' }}>
            <span>{label}</span>
            <input
              type="text"
              aria-label={label}
              value={value}
              placeholder={placeholder}
              disabled={running}
              onChange={(event) => setter(event.target.value)}
              maxLength={140}
              style={{ background: '#061320', color: '#E2F4FF', border: '1px solid #1E4976', borderRadius: '6px', padding: '0.38rem 0.5rem', font: 'inherit' }}
            />
          </label>
        ))}
      </div>
      <p style={{ margin: 0, fontSize: '0.78rem', color: '#FDE047' }}>
        Blank reference values are derived from geometry bounds and tagged <code>derived_from_bounds</code>.
        Blank directions use documented defaults ({'liftDir (0 0 1), dragDir (1 0 0), pitchAxis (0 1 0)'}).
        Supply explicit values for verification evidence.
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.55rem', alignItems: 'center' }}>
        <button
          type="button"
          onClick={runGeometryGci}
          disabled={!canRun}
          style={{ padding: '0.5rem 0.95rem', borderRadius: '6px', background: !canRun ? '#1E4976' : '#0EA5E9', color: !canRun ? '#94A3B8' : '#04101D', border: 'none', font: 'inherit', fontWeight: 600, cursor: !canRun ? 'not-allowed' : 'pointer', fontSize: '0.86rem' }}
        >
          {running ? 'Running STL/OBJ GCI…' : 'Run STL/OBJ 3D GCI'}
        </button>
        {!solverAvailable && (
          <span style={{ fontSize: '0.78rem', color: '#FDE047' }}>
            Light backend: returns a labelled synthetic preview, not OpenFOAM evidence.
          </span>
        )}
      </div>
      {error && <p role="alert" style={{ margin: 0, fontSize: '0.84rem', color: '#FDBA74' }}>{error}</p>}
      {progress && (
        <div role="status" className="geometry-gci-progress" style={{ fontSize: '0.82rem', color: '#93C5FD' }}>
          {progress}
        </div>
      )}
      {events.length > 0 && (
        <ul style={{ margin: 0, paddingLeft: '1.1rem', fontSize: '0.76rem', color: '#7FB6D4' }}>
          {events.map((line, index) => <li key={`${line}-${index}`}>{line}</li>)}
        </ul>
      )}

      {result && (
        <div className="geometry-gci-result" style={{ display: 'grid', gap: '0.6rem', fontSize: '0.82rem', color: '#B8D8E6' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
            <span style={{ display: 'inline-block', padding: '0.2rem 0.65rem', borderRadius: '999px', border: `1px solid ${result.status === 'completed' ? '#059669' : result.status === 'failed' ? '#DC2626' : '#CA8A04'}`, background: result.status === 'completed' ? 'rgba(16,185,129,0.14)' : result.status === 'failed' ? 'rgba(220,38,38,0.15)' : 'rgba(250,204,21,0.14)', color: result.status === 'completed' ? '#6EE7B7' : result.status === 'failed' ? '#FCA5A5' : '#FDE047', fontWeight: 600 }}>
              {result.status === 'completed' ? 'GCI COMPLETE' : result.status === 'failed' ? 'FAILED' : 'GCI INCONCLUSIVE'}
            </span>
            <span style={{ color: result.synthetic ? '#FDE047' : '#7DD3FC' }}>
              {result.synthetic ? 'SYNTHETIC PREVIEW · not OpenFOAM' : 'snappyStl3d · arbitrary STL/OBJ'}
            </span>
            <span data-testid="stl-gci-provenance" style={{ color: provenance?.verified ? '#6EE7B7' : '#FDBA74' }}>
              {provenance?.label ?? 'screening / unverified geometry'}
            </span>
          </div>
          {result.note && <p style={{ margin: 0 }}>{result.note}</p>}
          {result.error && <p role="alert" style={{ margin: 0, color: '#FCA5A5' }}>{result.error}</p>}
          {jobId && (
            <p style={{ margin: 0 }}>
              <a
                href={`${import.meta.env.BASE_URL}?job=${encodeURIComponent(jobId)}#cfd`}
                target="_blank"
                rel="noreferrer"
                style={{ color: '#38BDF8', fontWeight: 600 }}
              >
                Inspect solved surface and flow field in 3D Lab ↗
              </a>
            </p>
          )}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.8rem', fontSize: '0.78rem', color: '#93C5FD' }}>
            <span>source sha256: <code>{result.source?.sha256 ?? '—'}</code></span>
            {result.source?.format && <span>format {result.source.format}</span>}
            {result.source?.units && <span>units {result.source.units}</span>}
            {result.source?.watertight !== undefined && <span>watertight {String(result.source.watertight)}</span>}
            {reference?.reference_values_source && <span>references: {reference.reference_values_source}</span>}
          </div>
          {derived.length > 0 && (
            <p style={{ margin: 0, color: '#FDE047' }}>
              Derived from bounds: {derived.join(', ')}. Review before using for design.
            </p>
          )}
          {defaulted.length > 0 && (
            <p style={{ margin: 0, color: '#FDE047' }}>
              Documented defaults: {defaulted.join(', ')}.
            </p>
          )}
          {levels.length > 0 && (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
                <thead><tr>{['Level', 'Cells', 'h (m)', 'Cd', 'Cl', 'y+ avg/max', 'Mesh', 'Elapsed'].map((heading) => (
                  <th key={heading} style={{ textAlign: 'left', color: '#7DD3FC', padding: '0.3rem' }}>{heading}</th>
                ))}</tr></thead>
                <tbody>{levels.map((level) => (
                  <tr key={level.level}>
                    <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.level}</td>
                    <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.cells.toLocaleString()}</td>
                    <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.h_m ? level.h_m.toFixed(4) : '—'}</td>
                    <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.cd.toFixed(5)}</td>
                    <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F' }}>{level.cl.toFixed(5)}</td>
                    <td style={{ padding: '0.3rem', borderTop: '1px solid #16324F', color: (level.y_plus?.body_avg ?? 0) > 300 ? '#FDE047' : '#E2F4FF' }}>{level.y_plus ? `${level.y_plus.body_avg?.toFixed(0) ?? '—'} / ${level.y_plus.body_max?.toFixed(0) ?? '—'}` : '—'}</td>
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
              <div style={{ color: '#7FB6D4', fontSize: '0.72rem' }}>Cl GCI fine</div>
              <strong style={{ fontSize: '1rem', color: '#E0F2FE' }}>{typeof clGci?.gci_fine_percent === 'number' ? `${clGci.gci_fine_percent.toFixed(2)}%` : '—'}</strong>
            </div>
            <div style={{ background: '#081A2C', border: '1px solid #16324F', borderRadius: '6px', padding: '0.55rem' }}>
              <div style={{ color: '#7FB6D4', fontSize: '0.72rem' }}>h ratios r21 / r32</div>
              <strong style={{ fontSize: '1rem', color: result.h_ratios?.ok ? '#6EE7B7' : '#FDE047' }}>{typeof result.h_ratios?.r21 === 'number' ? `${result.h_ratios.r21.toFixed(2)} / ${result.h_ratios.r32?.toFixed(2) ?? '—'}` : '—'}</strong>
            </div>
          </div>
          {result.gate_failures && result.gate_failures.length > 0 && (
            <div role="note" style={{ color: '#FDE047' }}>
              Gate failures:
              <ul style={{ margin: '0.25rem 0 0 1.1rem', padding: 0 }}>
                {result.gate_failures.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          )}
          {cdGci?.warning && <p style={{ margin: 0, color: '#FDE047' }}>Cd: {cdGci.warning}</p>}
          {clGci?.warning && clGci.warning !== cdGci?.warning && <p style={{ margin: 0, color: '#FDE047' }}>Cl: {clGci.warning}</p>}
          {result.limitations && result.limitations.length > 0 && (
            <details>
              <summary style={{ cursor: 'pointer', color: '#38BDF8' }}>Limits and what this does not prove</summary>
              <ul style={{ margin: '0.4rem 0 0 1.1rem', padding: 0 }}>
                {result.limitations.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </details>
          )}
        </div>
      )}
    </div>
  );
}
