import { useEffect, useState, useRef } from 'react';
import { NACA_PRESETS } from '../data/naca';
import type { SceneContent } from '../data/scene';
import { inspectGeometry, type GeometryManifest } from '../lib/geometryInspect';
import { MODEL_ACCEPT, disposeObject, loadModelFile, type ModelLoadProgress } from '../lib/modelLoader';
import { isBenchyFlowModel, isStepPreviewFilename } from '../lib/flowStreamlines';
import { backendFetch } from '../lib/backendFetch';

type UploadLabel = 'EVENT' | 'SYSTEM' | 'ERROR';

interface UploadLogLine {
  label: UploadLabel;
  elapsed: number;
  message: string;
}

interface Props {
  content: SceneContent;
  onChange: (c: SceneContent) => void;
  flow: boolean;
  onFlowChange: (v: boolean) => void;
  backendOrigin: string;
}

const VALIDATABLE = new Set(['stl', 'obj']);

function formatVolume(manifest: GeometryManifest): string {
  const value = manifest.volume_m3 ?? manifest.volume;
  const unit = manifest.volume_m3 != null ? 'm³' : 'source units³';
  if (value === 0) return `0 ${unit}`;
  if (manifest.volume_m3 != null && value < 1e-6) return `${(value * 1e9).toFixed(2)} mm³`;
  if (value >= 1e6) return `${value.toExponential(2)} ${unit}`;
  return `${Number(value.toPrecision(4))} ${unit}`;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function estimateUploadProgress(fileName: string, bytes: number, elapsed: number, stage: string) {
  const isStep = /\.(step|stp)$/i.test(fileName);
  const sizeKb = Math.max(bytes / 1024, 1);
  const totalEstimate = isStep ? 4 + Math.max(2, sizeKb * 0.02) : 2 + Math.max(1, sizeKb * 0.002);
  const s = stage.toLowerCase();
  let fraction = 0.06;
  if (s.includes('reading file') || s.includes('selected')) {
    fraction = 0.05;
  } else if (s.includes('worker received') || s.includes('starting browser step worker')) {
    fraction = 0.1;
  } else if (s.includes('loading opencascade')) {
    fraction = 0.16;
  } else if (s.includes('opencascade') && s.includes('ready')) {
    fraction = 0.2 + 0.7 * Math.min(1, elapsed / totalEstimate);
  } else if (s.includes('tessellat')) {
    fraction = 0.2 + 0.7 * Math.min(1, elapsed / totalEstimate);
  } else if (s.includes('tessellation complete') || s.includes('returned')) {
    fraction = 0.92;
  } else if (s.includes('building') || s.includes('normalized')) {
    fraction = 0.95 + 0.03 * Math.min(1, elapsed / totalEstimate);
  } else if (s.includes('hash')) {
    fraction = 0.97;
  } else if (s.includes('checking') || s.includes('requesting')) {
    fraction = 0.985;
  } else {
    fraction = Math.min(0.9, 0.15 + 0.65 * Math.min(1, elapsed / totalEstimate));
  }
  const percent = Math.max(3, Math.min(96, Math.round(fraction * 100)));
  const remaining = Math.max(0, totalEstimate - elapsed);
  const etaLabel = remaining > 0.8 ? `~${Math.round(remaining)} s` : 'finishing…';
  return { percent, etaLabel, totalEstimate: Math.round(totalEstimate) };
}

export function ModelUploader({ content, onChange, flow, onFlowChange, backendOrigin }: Props) {
  const restoredNaca = content.kind === 'naca' ? content.code : null;
  const [selectedNaca, setSelectedNaca] = useState<string>(() =>
    restoredNaca && NACA_PRESETS.some((p) => p.code === restoredNaca) ? restoredNaca : 'custom',
  );
  const [customNaca, setCustomNaca] = useState(restoredNaca ?? '4415');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [manifest, setManifest] = useState<GeometryManifest | null>(null);
  const [validation, setValidation] = useState<'idle' | 'checking' | 'offline' | 'unsupported' | 'error'>('idle');
  const [validationError, setValidationError] = useState<string | null>(null);
  const [uploadStage, setUploadStage] = useState('');
  const [uploadFileName, setUploadFileName] = useState('');
  const [uploadBytes, setUploadBytes] = useState(0);
  const [uploadElapsed, setUploadElapsed] = useState(0);
  const [uploadLog, setUploadLog] = useState<UploadLogLine[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const tokenRef = useRef(1);
  const validationRef = useRef(0);
  const uploadStartRef = useRef<number | null>(null);
  const stepPreview = content.kind === 'model' && isStepPreviewFilename(content.filename);
  const benchyFlow = content.kind === 'model' && isBenchyFlowModel(content.filename, content.sphere);
  const solvedFlow = content.kind === 'model' && Boolean(content.flowUrl);
  const progress = loading
    ? estimateUploadProgress(uploadFileName, uploadBytes, uploadElapsed, uploadStage)
    : null;

  const pushLog = (label: UploadLabel, message: string) => {
    const elapsed = uploadStartRef.current != null
      ? (Date.now() - uploadStartRef.current) / 1000
      : 0;
    setUploadLog((prev) => [...prev.slice(-99), { label, elapsed, message }]);
  };

  useEffect(() => {
    if (!loading) return;
    const id = window.setInterval(() => {
      if (uploadStartRef.current != null) {
        setUploadElapsed((Date.now() - uploadStartRef.current) / 1000);
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [loading]);

  const nextToken = () => ++tokenRef.current;

  const applyNaca = (code?: string) => {
    const c = (code ?? (selectedNaca === 'custom' ? customNaca : selectedNaca)).trim();
    if (!/^\d{4}$/.test(c)) {
      setError('NACA code must be exactly 4 digits (e.g. 4415, 2412, 0012)');
      return;
    }
    setError(null);
    validationRef.current += 1;
    setManifest(null);
    setValidation('idle');
    setValidationError(null);
    setUploadLog([]);
    setUploadStage('');
    setUploadFileName('');
    setUploadBytes(0);
    if (content.kind === 'model') disposeObject(content.object);
    onChange({ kind: 'naca', code: c, token: nextToken() });
  };

  const handleFile = async (file: File) => {
    setError(null);
    setManifest(null);
    setValidation('idle');
    setValidationError(null);
    setUploadLog([]);
    setUploadFileName(file.name);
    setUploadBytes(file.size);
    const ext = (file.name.split('.').pop() || '').toLowerCase();
    uploadStartRef.current = Date.now();
    setUploadElapsed(0);
    setUploadStage('reading file');
    setLoading(true);
    const validationToken = ++validationRef.current;
    pushLog('EVENT', `selected ${file.name} (${formatFileSize(file.size)}, .${ext || 'unknown'}); starting browser preview`);
    if (ext === 'step' || ext === 'stp') {
      pushLog(
        'SYSTEM',
        `STEP preview uses local OpenCASCADE WebAssembly; SketchForge-3D CAD editor is optional and not required`,
      );
    } else if (VALIDATABLE.has(ext)) {
      pushLog(
        'SYSTEM',
        `STL/OBJ preview parses locally; backend watertightness check is optional and runs when connected`,
      );
    }
    pushLog(
      'SYSTEM',
      `backend=${backendOrigin ? backendOrigin : 'offline (STL/OBJ watertight check will be skipped)'} · Worker=${typeof Worker !== 'undefined' ? 'available' : 'unavailable'}`,
    );
    const onProgress = (progress: ModelLoadProgress) => {
      if (validationToken !== validationRef.current) return;
      setUploadStage(progress.message);
      pushLog('EVENT', `${progress.message} (${progress.elapsed_ms} ms)`);
    };
    try {
      const { object, sphere } = await loadModelFile(file, onProgress);
      if (validationToken !== validationRef.current) {
        disposeObject(object);
        return;
      }
      let flowUrl: string | undefined;
      let flowJobId: string | undefined;
      let flowSource: string | undefined;
      if (VALIDATABLE.has(ext) && backendOrigin && typeof crypto !== 'undefined' && crypto.subtle) {
        try {
          setUploadStage('hashing geometry for solved-flow match');
          pushLog('EVENT', `hashing ${file.name} (SHA-256) and querying /api/flow-match`);
          const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
          const sha = Array.from(new Uint8Array(digest))
            .map((byte) => byte.toString(16).padStart(2, '0'))
            .join('');
          pushLog('EVENT', `sha256=${sha.slice(0, 16)}…`);
          const origin = backendOrigin.replace(/\/+$/, '');
          const matchRes = await backendFetch(`${origin}/api/flow-match?sha256=${sha}`);
          if (matchRes.ok) {
            const match = await matchRes.json() as {
              matched?: boolean;
              job_id?: string;
              kind?: string;
              streamlines_url?: string;
              source?: { filename?: string };
              detail?: string;
            };
            if (match.matched !== false && match.job_id && match.streamlines_url) {
              flowJobId = match.job_id;
              flowUrl = `${origin}${match.streamlines_url}`;
              flowSource = match.source?.filename ?? file.name;
              pushLog('EVENT', `matched solved ${match.kind ?? 'CFD'} job ${match.job_id.slice(0, 8)}; hero uses per-model solved streamlines`);
            } else {
              pushLog('SYSTEM', `no completed solved job matches ${file.name} (${match.detail ?? 'no matching geometry'}); hero uses potential-flow streamlines until a solve runs`);
            }
          } else {
            pushLog('SYSTEM', `flow-match returned HTTP ${matchRes.status} for ${file.name}; hero uses potential-flow streamlines`);
          }
        } catch (e) {
          pushLog('SYSTEM', `solved-flow match skipped: ${e instanceof Error ? e.message : String(e)}`);
        }
      } else if (VALIDATABLE.has(ext)) {
        pushLog('SYSTEM', 'backend offline or SubtleCrypto unavailable; skipped per-model solved-flow match');
      }
      if (content.kind === 'model') disposeObject(content.object);
      onChange({
        kind: 'model',
        object,
        filename: file.name,
        filesize: file.size,
        sphere,
        flowUrl,
        flowJobId,
        flowSource,
        token: nextToken(),
      });
      pushLog(
        'EVENT',
        `model ready: radius ${sphere.radius.toFixed(3)} scene units${flowJobId ? ` · solved flow from job ${flowJobId.slice(0, 8)}` : ''}`,
      );
      setLoading(false);
      setUploadStage('');

      if (!VALIDATABLE.has(ext)) {
        setValidation('unsupported');
        pushLog('EVENT', `.${ext} loaded for preview; watertightness check supports STL/OBJ exports`);
      } else if (!backendOrigin) {
        setValidation('offline');
        pushLog('SYSTEM', 'backend offline; skipped STL/OBJ watertightness inspection');
      } else {
        setValidation('checking');
        setUploadStage('checking watertightness with backend');
        pushLog('EVENT', `requesting /api/geometry/inspect for ${file.name}`);
        try {
          const result = await inspectGeometry(file, backendOrigin);
          if (validationToken === validationRef.current) {
            setManifest(result);
            setValidation('idle');
            pushLog(
              'EVENT',
              `watertight=${result.watertight} triangles=${result.triangles} components=${result.components ?? 1} orientation=${result.orientation ?? 'unknown'}`,
            );
          }
        } catch (e) {
          if (validationToken === validationRef.current) {
            const checkMsg = e instanceof Error ? e.message : 'Geometry check failed';
            setValidationError(checkMsg);
            setValidation('error');
            pushLog('ERROR', `geometry check: ${checkMsg}`);
          }
        } finally {
          if (validationToken === validationRef.current) setUploadStage('');
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? `${e.name}: ${e.message}` : String(e);
      pushLog('ERROR', msg);
      if (validationToken === validationRef.current) {
        setError(e instanceof Error ? e.message : 'Failed to load file');
      }
    } finally {
      if (validationToken === validationRef.current) {
        setLoading(false);
        setUploadStage('');
        uploadStartRef.current = null;
      }
    }
  };

  const reset = () => {
    validationRef.current += 1;
    uploadStartRef.current = null;
    setError(null);
    setManifest(null);
    setValidation('idle');
    setValidationError(null);
    setUploadLog([]);
    setUploadStage('');
    setUploadFileName('');
    setUploadBytes(0);
    setUploadElapsed(0);
    if (content.kind === 'model') disposeObject(content.object);
    onChange({ kind: 'default', token: nextToken() });
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) handleFile(file);
  };

  const geometryWarning = manifest?.warnings.find(
    (warning) => !warning.startsWith('units unknown'),
  );

  const statusLabel =
    content.kind === 'default'
      ? 'Default NACA 16-series'
      : content.kind === 'naca'
      ? `NACA ${content.code}`
      : `${content.filename} · ${formatFileSize(content.filesize)}`;

  return (
    <>
      {/* NACA */}
      <div className="sidebar-section">
        <div className="sidebar-section-label">NACA airfoil</div>
        <select
          aria-label="NACA airfoil preset"
          value={selectedNaca}
          onChange={(e) => {
            setSelectedNaca(e.target.value);
            if (e.target.value !== 'custom') applyNaca(e.target.value);
          }}
          className="upload-select"
        >
          <option value="custom">Custom…</option>
          {NACA_PRESETS.map((p) => (
            <option key={p.code} value={p.code}>{p.label}</option>
          ))}
        </select>
        {selectedNaca === 'custom' && (
          <div className="upload-row">
            <input
              type="text"
              value={customNaca}
              onChange={(e) => setCustomNaca(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') applyNaca(); }}
              maxLength={4}
              placeholder="4415"
              className="upload-input"
              aria-label="NACA 4-digit code"
            />
            <button type="button" onClick={() => applyNaca()} className="upload-btn">
              Apply
            </button>
          </div>
        )}
      </div>

      {/* 3D model */}
      <div className="sidebar-section">
        <div className="sidebar-section-label">3D model</div>
        <input
          ref={fileRef}
          type="file"
          accept={MODEL_ACCEPT}
          style={{ display: 'none' }}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) handleFile(f);
            e.target.value = '';
          }}
        />
        <div
          className={`upload-drop ${dragging ? 'drag' : ''} ${loading ? 'loading' : ''}`}
          onDragEnter={(e) => { e.preventDefault(); setDragging(true); }}
          onDragOver={(e) => { e.preventDefault(); }}
          onDragLeave={(e) => {
            if (e.currentTarget === e.target) setDragging(false);
          }}
          onDrop={onDrop}
          onClick={() => !loading && fileRef.current?.click()}
          role="button"
          tabIndex={0}
          aria-busy={loading}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') fileRef.current?.click();
          }}
        >
          {loading ? (
            <>
              <span className="upload-drop-spinner" aria-hidden="true" />
              <span className="upload-drop-text">Loading {uploadFileName || 'file'}…</span>
              <span className="upload-drop-hint">
                {progress?.percent ?? 0}% · {uploadElapsed.toFixed(1)} s elapsed · ETA {progress?.etaLabel ?? '…'}
              </span>
            </>
          ) : (
            <>
              <span className="upload-drop-icon" aria-hidden="true">⬆</span>
              <span className="upload-drop-text">
                Drop file or click
              </span>
              <span className="upload-drop-hint">
                .stl .obj .gltf .glb .ply .fbx .dae .3mf .wrl .step .stp
              </span>
            </>
          )}
        </div>
        {loading && progress && (
          <div
            className="upload-progress"
            role="progressbar"
            aria-label="3D model import progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress.percent}
            aria-valuetext={`${uploadStage} · ${progress.percent}% · ${uploadElapsed.toFixed(1)} s elapsed · ETA ${progress.etaLabel}`}
          >
            <span className="upload-progress-fill" style={{ width: `${progress.percent}%` }} />
          </div>
        )}
        {(loading || uploadLog.length > 0) && (
          <div className="upload-what upload-diagnostics" role="status" aria-live="polite">
            <div className="upload-what-head">
              <span className="upload-what-title">What's really happening</span>
              {loading && progress && (
                <span className="upload-what-timing">
                  {progress.percent}% · {uploadElapsed.toFixed(1)} s · ETA {progress.etaLabel}
                </span>
              )}
            </div>
            <div className="upload-what-stage">
              {loading ? (uploadStage || 'starting…') : 'Upload finished — transcript below'}
            </div>
            <ol className="upload-what-log">
              {uploadLog.map((line, index) => (
                <li key={`${index}-${line.label}-${line.message}`} className={`upload-log-${line.label.toLowerCase()}`}>
                  <span className="upload-log-label">[{line.label}]</span>{' '}
                  <span className="upload-log-time">{line.elapsed.toFixed(1)}s</span>{' '}
                  {line.message}
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>

      {/* Flow toggle */}
      <div className="sidebar-section">
        <div className="sidebar-section-label">
          Flow streamlines
        </div>
        <label className="toggle-row">
          <input
            type="checkbox"
            checked={flow}
            onChange={(e) => onFlowChange(e.target.checked)}
          />
          <span className="toggle-label">
            {flow
              ? solvedFlow
                ? `On — solved streamlines · job ${content.flowJobId?.slice(0, 8) ?? ''}`
                : benchyFlow
                ? 'On — OpenFOAM level-3 streamlines'
                : 'On — potential-flow streamlines'
              : 'Off — model only'}
          </span>
        </label>
        <div className="flow-source-note">
          {solvedFlow
            ? `Per-model solved OpenFOAM streamlines from job ${content.flowJobId ?? ''} (${content.flowSource ?? content.filename}); matched by STL/OBJ SHA-256.`
            : stepPreview
            ? 'STEP preview: OpenFOAM solves accept STL/OBJ only, so hero streamlines are potential-flow around the actual STEP preview bounds (no reference-STL mismatch). Use the STL/OBJ source for measured streamlines.'
            : benchyFlow
            ? '3DBenchy: actual OpenFOAM simpleFoam level-3 streamlines from the solved flow field.'
            : 'Potential-flow streamlines around the body bounds; illustrative, not measured CFD. Run a solved STL/OBJ job and re-upload to load per-model solved streamlines.'}
        </div>
      </div>

      {/* Status */}
      <div className="upload-status">
        <span title={statusLabel}>Showing: {statusLabel}</span>
        {content.kind !== 'default' && (
          <button type="button" onClick={reset} className="upload-reset">
            Reset
          </button>
        )}
      </div>

      {manifest && (
        <div className={`geometry-status ${manifest.watertight ? 'ok' : 'warn'}`} role="status">
          <span className="geometry-status-head">
            {manifest.watertight ? 'Watertight' : 'Not watertight'} · {manifest.triangles} triangles
          </span>
          <span className="geometry-status-detail">
            {manifest.watertight
              ? `Volume ${formatVolume(manifest)} · ${manifest.vertices} vertices`
              : `${manifest.boundary_edges} open edges · ${manifest.nonmanifold_edges} non-manifold`}
          </span>
          {geometryWarning && (
            <span className="geometry-status-warning">{geometryWarning}</span>
          )}
        </div>
      )}
      {validation === 'checking' && (
        <div className="geometry-status" role="status">Checking CAD export…</div>
      )}
      {validation === 'offline' && (
        <div className="geometry-status muted">Connect the local backend to check STL/OBJ watertightness.</div>
      )}
      {validation === 'unsupported' && content.kind === 'model' && (
        <div className="geometry-status muted">Watertightness check supports STL and OBJ exports.</div>
      )}
      {validation === 'error' && (
        <div className="upload-error">Geometry check: {validationError}</div>
      )}

      {error && <div className="upload-error">{error}</div>}
    </>
  );
}
