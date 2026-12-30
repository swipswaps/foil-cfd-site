import { useEffect, useRef, useState } from 'react';
import { CanvasBoundary } from '../components/CanvasBoundary';
import { FoilScene } from '../components/FoilScene';
import type { SceneContent } from '../data/scene';
import { MODEL_ACCEPT, disposeObject, loadModelFile } from '../lib/modelLoader';

const MEDIA = `${import.meta.env.BASE_URL}media/`;

const VIDEOS = [
  {
    id: 'benchy-flow',
    title: '3DBenchy solved flow field (level 3)',
    meta: 'OpenFOAM level-3 · y=0 slice · rotating view · H.264 MP4',
    note: 'Actual solver output: velocity magnitude |U| on the mid-plane and 3DBenchy body, rendered from /api/jobs/<id>/flow.vtp with PyVista under Xvfb.',
    src: `${MEDIA}foil-cfd-3dbenchy-flow.mp4`,
    poster: `${MEDIA}foil-cfd-3dbenchy-flow.png`,
    muted: true,
  },
  {
    id: 'benchy-flow-viewer',
    title: 'In-browser flow lab · 3DBenchy level 3',
    meta: 'Chrome walkthrough · rotate/zoom/probe · H.264 MP4',
    note: 'Loads the completed GCI job in the 3D Lab, switches to Flow field slice, toggles velocity vectors, rotates, zooms and probes the solved fields.',
    src: `${MEDIA}foil-cfd-3dbenchy-flow-viewer.mp4`,
    poster: `${MEDIA}foil-cfd-3dbenchy-flow-viewer.png`,
    muted: true,
  },
  {
    id: 'benchy',
    title: '3DBenchy arbitrary STL → 3D GCI (process)',
    meta: '27.6 min OpenFOAM GCI run · 6 screenshots · MP4',
    note: 'Process recording: upload, watertight validation, three nested snappyHexMesh levels, simpleFoam, and result gates. See the flow-field clips above for the solved velocity field.',
    src: `${MEDIA}foil-cfd-3dbenchy-e2e.mp4`,
    poster: `${MEDIA}foil-cfd-3dbenchy-e2e.png`,
    muted: true,
  },
  {
    id: 'ux-audit',
    title: 'CI computer-use UX audit',
    meta: 'Hydrofoil deliverable, lab handoff, exports, responsive layout',
    note: 'Intent guide, operating envelope, trade study, physics screens, phone sidebar, and accessibility checks.',
    src: `${MEDIA}foil-cfd-ux-audit.mp4`,
    poster: `${MEDIA}foil-cfd-ux-audit.png`,
  },
  {
    id: 'study',
    title: 'Hydrofoil study walkthrough',
    meta: 'e-Foil Cruiser design study',
    note: 'Mission, geometry, operating envelope, solver preflight, GCI, and candidate comparison.',
    src: `${MEDIA}foil-cfd-study-walkthrough.mp4`,
    poster: `${MEDIA}foil-cfd-study-walkthrough.png`,
  },
  {
    id: 'live-solve',
    title: 'Live solver walkthrough',
    meta: '95 s recorded walkthrough',
    note: 'Connect the local OpenFOAM backend, submit a 3D case, poll the job, and inspect the result.',
    src: `${MEDIA}foil-cfd-demo-live-solve.mp4`,
    poster: `${MEDIA}foil-cfd-demo-live-solve.png`,
  },
  {
    id: 'guide',
    title: 'Guide tour',
    meta: '14 s recorded tour',
    note: 'How the in-app guide is organized and filtered.',
    src: `${MEDIA}foil-cfd-demo-guide.mp4`,
    poster: `${MEDIA}foil-cfd-demo-guide.png`,
  },
];

function MediaVideo({ video }: { video: (typeof VIDEOS)[number] }) {
  const [playing, setPlaying] = useState(false);
  const ref = useRef<HTMLVideoElement>(null);
  const play = () => {
    const el = ref.current;
    if (!el) return;
    void el.play().catch(() => {});
  };
  return (
    <div className="media-video-wrap">
      <video
        ref={ref}
        className="media-video"
        controls
        muted={video.muted}
        playsInline
        preload="metadata"
        poster={video.poster}
        aria-label={video.title}
        data-video-id={video.id}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      >
        <source src={video.src} type="video/mp4" />
        Your browser cannot play this MP4 inline. Use the download link below.
      </video>
      {!playing && (
        <button
          type="button"
          className="media-video-play"
          onClick={play}
          aria-label={`Play ${video.title}`}
        >
          ▶ Play
        </button>
      )}
    </div>
  );
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function Model3DPlayer() {
  const [content, setContent] = useState<SceneContent>({ kind: 'default', token: 0 });
  const [loading, setLoading] = useState(false);
  const [loadingStep, setLoadingStep] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState('');
  const [loadingElapsed, setLoadingElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const contentRef = useRef<SceneContent>(content);
  const loadRef = useRef(0);
  const tokenRef = useRef(1);
  const fileRef = useRef<HTMLInputElement>(null);
  const loadStartRef = useRef<number | null>(null);

  useEffect(() => {
    if (!loading) return;
    const id = window.setInterval(() => {
      if (loadStartRef.current != null) {
        setLoadingElapsed((Date.now() - loadStartRef.current) / 1000);
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [loading]);

  const applyContent = (next: SceneContent) => {
    if (contentRef.current.kind === 'model') disposeObject(contentRef.current.object);
    contentRef.current = next;
    setContent(next);
  };

  const handleFile = async (file: File) => {
    setError(null);
    loadStartRef.current = Date.now();
    setLoadingElapsed(0);
    setLoadingDetail('reading file');
    setLoading(true);
    setLoadingStep(/\.(step|stp)$/i.test(file.name));
    const loadToken = ++loadRef.current;
    try {
      const { object, sphere } = await loadModelFile(file, (progress) => {
        if (loadToken !== loadRef.current) return;
        setLoadingDetail(progress.message);
        setLoadingElapsed(progress.elapsed_ms / 1000);
      });
      if (loadToken !== loadRef.current) {
        disposeObject(object);
        return;
      }
      applyContent({
        kind: 'model',
        object,
        filename: file.name,
        filesize: file.size,
        sphere,
        token: ++tokenRef.current,
      });
    } catch (e) {
      if (loadToken === loadRef.current) {
        setError(e instanceof Error ? e.message : 'Failed to load 3D file');
      }
    } finally {
      if (loadToken === loadRef.current) {
        setLoading(false);
        setLoadingStep(false);
        setLoadingDetail('');
        loadStartRef.current = null;
      }
    }
  };

  const reset = () => {
    loadRef.current += 1;
    loadStartRef.current = null;
    setLoading(false);
    setLoadingStep(false);
    setLoadingDetail('');
    setLoadingElapsed(0);
    setError(null);
    applyContent({ kind: 'default', token: ++tokenRef.current });
  };

  const status = loading
    ? `${loadingDetail || (loadingStep ? 'Tessellating STEP/STP locally with OpenCASCADE…' : 'Loading 3D file…')} · ${loadingElapsed.toFixed(1)} s`
    : content.kind === 'model'
      ? `${content.filename} · ${formatFileSize(content.filesize)}`
      : 'Sample NACA 16-series airfoil';

  return (
    <div className="media-3d-card">
      <div className="media-3d-head">
        <div>
          <h3>3D file player</h3>
          <p>
            Open a local 3D model directly in the browser: STL, OBJ, glTF, GLB, PLY, FBX, DAE, 3MF, WRL,
            STEP, or STP (up to 50 MB). Nothing is uploaded to a server; STEP/STP is tessellated locally with
            OpenCASCADE WebAssembly.
          </p>
        </div>
        <div className="media-3d-actions">
          <input
            ref={fileRef}
            id="media-3d-file"
            type="file"
            accept={MODEL_ACCEPT}
            style={{ display: 'none' }}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) handleFile(file);
              e.target.value = '';
            }}
          />
          <button type="button" className="media-btn" onClick={() => fileRef.current?.click()} disabled={loading}>
            Choose 3D file
          </button>
          <button type="button" className="media-btn media-btn-ghost" onClick={reset} disabled={loading || content.kind === 'default'}>
            Reset
          </button>
        </div>
      </div>
      <p className="media-3d-status" role="status" aria-live="polite">
        {status}
      </p>
      {error && <p className="media-3d-error" role="alert">{error}</p>}
      {content.kind === 'model' ? (
        <div className="media-3d-stage" role="region" aria-label="3D file player preview">
          <CanvasBoundary>
            <FoilScene
              content={content}
              flow={false}
              speed={2}
              rotationX={0}
              rotationY={0}
              rotationZ={0}
            />
          </CanvasBoundary>
        </div>
      ) : (
        <div className="media-3d-placeholder">
          Choose a local 3D file to render it here. Orbit with drag, zoom with the wheel, and press Reset to clear.
        </div>
      )}
      <p className="media-3d-hint">
        For full CFD solves and field-coloured results, use the 3D Lab tab above. STL/OBJ watertightness checks
        use the local backend, same as the sidebar 3D model uploader. Large STEP/STP files can take up to a
        minute to tessellate locally; the rest of the page stays responsive while it runs in a worker.
      </p>
    </div>
  );
}

export function MediaSection() {
  return (
    <section id="media" className="media-section" aria-labelledby="media-title">
      <header className="media-header">
        <h2 id="media-title" className="media-title">Demos &amp; 3D files</h2>
        <p className="media-intro">
          Native in-page video players for every recorded walkthrough, plus a local 3D file viewer.
          The 3DBenchy set covers the full upload → validation → 3-level GCI workflow, the actual
          level-3 velocity-field slice, and the in-browser 3D Lab flow viewer.
        </p>
      </header>

      <div className="media-grid">
        {VIDEOS.map((video) => (
          <article key={video.id} className="media-card">
            <MediaVideo video={video} />
            <div className="media-card-body">
              <h3>{video.title}</h3>
              <p className="media-meta">{video.meta}</p>
              <p className="media-note">{video.note}</p>
              <a className="media-link" href={video.src} target="_blank" rel="noreferrer">
                Open / download MP4 ↗
              </a>
            </div>
          </article>
        ))}
      </div>

      <Model3DPlayer />
    </section>
  );
}
