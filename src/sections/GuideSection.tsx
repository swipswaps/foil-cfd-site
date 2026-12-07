import { useMemo, useState } from 'react';

interface GuideItem {
  id: string;
  area: string;
  title: string;
  what: string;
  how: string[];
  note?: string;
}

interface GuideArea {
  id: string;
  title: string;
  blurb: string;
}

const AREAS: GuideArea[] = [
  {
    id: 'start',
    title: 'Start here',
    blurb: 'The two views, the sidebar, and the solver status pill.',
  },
  {
    id: 'sidebar',
    title: 'Sidebar tools',
    blurb: 'Everything in the slide-out panel: scene, solve controls, telemetry, and CAD.',
  },
  {
    id: 'lab',
    title: '3D Lab tools',
    blurb: 'The scientific viewer: colour, camera, probe, exports, and the Cp chart.',
  },
  {
    id: 'analysis',
    title: 'Analysis cards',
    blurb: 'Screening and solver cards below the viewer.',
  },
  {
    id: 'data',
    title: 'Data and truth',
    blurb: 'What is live, what is synthetic, and what a number actually means.',
  },
  {
    id: 'backend',
    title: 'Backend and offline',
    blurb: 'Connecting, self-hosting, restarts, and dropped connections.',
  },
  {
    id: 'hydro',
    title: 'Hydro page',
    blurb: 'The separate hydrofoil/cavitation screen at hydro.html.',
  },
  {
    id: 'keys',
    title: 'Keyboard and accessibility',
    blurb: 'Shortcuts that work without a mouse.',
  },
  {
    id: 'help',
    title: 'Troubleshooting',
    blurb: 'The usual causes and the first thing to check.',
  },
];

const ITEMS: GuideItem[] = [
  // Start here
  {
    id: 'views',
    area: 'start',
    title: 'Overview and 3D Lab tabs',
    what: 'Two views of the same model. Overview is the lightweight scene; 3D Lab is the scientific viewer with VTK, probing, charts, and exports.',
    how: [
      'Use the Overview / 3D Lab tabs at the top to switch. The Lab loads on first use, then stays warm.',
      'On small screens open the sidebar (☰) to reach the scene controls.',
    ],
    note: 'NACA and uploaded models in Overview are previews, not solver output.',
  },
  {
    id: 'sidebar-open',
    area: 'start',
    title: 'Sidebar (☰)',
    what: 'The slide-out panel holding every scene and solve control.',
    how: [
      'Click the ☰ menu (or the hamburger) to open it; click the backdrop or press Esc to close.',
      'Keyboard focus returns to the menu button when it closes.',
    ],
  },
  {
    id: 'solver-pill',
    area: 'start',
    title: 'Solver status pill',
    what: 'Tells you whether a local OpenFOAM backend is reachable and whether the solver is available.',
    how: [
      'When the pill reports the solver ready, a full solve can run. “Static demo” means synthetic previews only.',
      'If it is not ready, press Retry. Open “Technical details” for connection and solver diagnostics.',
    ],
  },

  // Sidebar
  {
    id: 'device',
    area: 'sidebar',
    title: 'Preview device',
    what: 'Forces the layout to Auto, Phone, Tablet, or Desktop so you can see how the page adapts.',
    how: ['Pick a size. Auto follows the real viewport and is the normal choice.'],
  },
  {
    id: 'naca',
    area: 'sidebar',
    title: 'NACA airfoil',
    what: 'Generates a 4-digit NACA airfoil preview from its code.',
    how: [
      'Choose a preset, or pick Custom and type a 4-digit code such as 4415, then Apply.',
      'The code must be exactly four digits.',
    ],
    note: 'This is a synthetic preview; run a live solve for solver numbers.',
  },
  {
    id: 'upload',
    area: 'sidebar',
    title: '3D model upload',
    what: 'Loads your own model (STL, OBJ, GLTF, GLB, PLY, FBX, DAE, 3MF, WRL) into the scene.',
    how: [
      'Drag a file onto the drop zone, or click it to choose a file (max 50 MB).',
      'After loading, the status line shows the file. Press Reset to return to the default airfoil.',
    ],
    note: 'Watertightness is checked for STL and OBJ only, and only when the backend is connected.',
  },
  {
    id: 'flow',
    area: 'sidebar',
    title: 'Potential-flow particles',
    what: 'Toggles the illustrative particle stream around the object.',
    how: ['Turn it On to show particles, Off for the model alone. Rotate the object to change its angle to the wind.'],
    note: 'These particles are illustrative, not CFD streamlines.',
  },
  {
    id: 'rotation',
    area: 'sidebar',
    title: 'Object rotation (pitch, yaw, roll)',
    what: 'Rotates the preview object so you can see its angle to the wind.',
    how: [
      'Pitch is Z, Yaw is Y, Roll is X. Drag a slider or use the arrow keys on it.',
      'Press Reset to return all angles to zero.',
    ],
  },
  {
    id: 'speed',
    area: 'sidebar',
    title: 'Speed',
    what: 'Sets the preview free-stream speed used by the scene and the screening cards.',
    how: ['Drag the slider (0.5–5×). The Lab header turns it into U∞, Reynolds number, and dynamic pressure.'],
    note: 'A live solve uses its own case inlet, not this slider.',
  },
  {
    id: 'case',
    area: 'sidebar',
    title: 'Solve case',
    what: 'Chooses which case the solver runs.',
    how: ['Open the dropdown and pick a case. Cases marked “(screening)” are not yet validated against evidence.'],
    note: 'Benchmark cases are hidden from this menu; they are for validation runs only.',
  },
  {
    id: 'solve',
    area: 'sidebar',
    title: 'Run live solve / Preview field',
    what: 'Starts a real OpenFOAM solve when the solver is available; otherwise renders a synthetic field preview.',
    how: [
      'Press the button. A live solve queues, meshes, solves, then post-processes.',
      'Watch the job steps and telemetry below the button while it runs.',
    ],
    note: 'External bluff-body cases use snappyHexMesh and take several minutes; the 2D channel case is about 30 seconds.',
  },
  {
    id: 'job-controls',
    area: 'sidebar',
    title: 'Stop watching, Reconnect, Run again',
    what: 'Controls for a run that is in progress or has ended.',
    how: [
      'Stop watching stops the browser polling; the solver may keep running on the host.',
      'Reconnect retries after a dropped connection. Run again starts a fresh job after a failure.',
    ],
  },
  {
    id: 'steps',
    area: 'sidebar',
    title: 'Job steps',
    what: 'Shows where the job is: Meshing, Solving, Post-processing.',
    how: ['Read it left to right; the active step is highlighted.'],
  },
  {
    id: 'telemetry',
    area: 'sidebar',
    title: 'Live telemetry and system line',
    what: 'The solver’s current numbers and the host’s health while a job runs.',
    how: [
      'Telemetry: Time, Cd (drag coefficient), Cl (lift coefficient), residuals, continuity, and execution time.',
      'System line: elapsed, timeout left, log age, load, memory, free disk, process id/state, memory use, and CPU time.',
    ],
    note: 'Cd and Cl are correct only when the case has forceCoeffs output and an accurate reference area.',
  },
  {
    id: 'stall',
    area: 'sidebar',
    title: 'Stalled alert',
    what: 'Warns when the solver is running but the log stops growing for five seconds or more.',
    how: ['Read the application messages in the alert; copy them when asking for help.'],
  },
  {
    id: 'messages',
    area: 'sidebar',
    title: 'Job messages and Solver output',
    what: 'The event history and the raw solver log tail.',
    how: ['Expand the disclosures to inspect phases, warnings, errors, and application lines.'],
  },
  {
    id: 'copy-id',
    area: 'sidebar',
    title: 'Copy ID',
    what: 'Copies the job id so you can share or reopen the run.',
    how: ['Press Copy ID. Reopen a run with the ?job=… URL parameter.'],
  },
  {
    id: 'recenter',
    area: 'sidebar',
    title: 'Last probe · re-center',
    what: 'Re-centers the 3D camera on the last probed point.',
    how: ['Probe the surface, then press this row in the sidebar.'],
  },
  {
    id: 'selfhost',
    area: 'sidebar',
    title: 'Self-host the solver',
    what: 'Instructions for running the OpenFOAM backend on your own machine.',
    how: [
      'On the host with Docker, run docker compose up --build -d, then press Connect again.',
      'Allow local-network access if the browser asks.',
    ],
  },
  {
    id: 'cad',
    area: 'sidebar',
    title: 'CAD editor (SketchForge-3D)',
    what: 'Opens the local CAD editor for importing STL, running booleans, and exporting STL/OBJ/STEP.',
    how: [
      'When detected, press “Open SketchForge-3D”.',
      'If it is not detected, press Retry or self-host the editor container.',
    ],
  },

  // 3D Lab
  {
    id: 'colour',
    area: 'lab',
    title: 'Colour by',
    what: 'Chooses which field the surface is coloured by.',
    how: ['Pick a field from the menu. The legend shows its low-to-high range; vector fields are shown by magnitude.'],
  },
  {
    id: 'copy-link',
    area: 'lab',
    title: 'Copy link',
    what: 'Copies a URL that restores this lab view (field, rotation, speed, case, and job).',
    how: ['Press Copy link, then share the URL.'],
  },
  {
    id: 'freestream',
    area: 'lab',
    title: 'Free-stream strip',
    what: 'The conditions used for the plotted quantities: U∞ (speed), c (chord), Re (Reynolds number), q∞ (dynamic pressure), T∞ (temperature), Cn (normal force).',
    how: ['Hover any value for its definition. A solved surface marks U∞ as “data” when it is estimated from the solution.'],
  },
  {
    id: 'viewer',
    area: 'lab',
    title: '3D viewer camera',
    what: 'Orbits, zooms, and resets the scientific 3D view.',
    how: [
      'Drag to orbit, scroll or pinch to zoom. Click the surface to probe.',
      'Focus the canvas and use the arrow keys to orbit, + / − to zoom, and R to reset.',
      'Reset, Top, and Side snap the camera to standard views.',
    ],
  },
  {
    id: 'vectors',
    area: 'lab',
    title: 'Velocity vectors',
    what: 'Arrow glyphs showing the stored surface velocity direction, coloured by speed |U|.',
    how: ['Press Velocity vectors when the dataset has a U field. Press again to hide them.'],
    note: 'These are surface vectors, not streamlines.',
  },
  {
    id: 'probe',
    area: 'lab',
    title: 'Probe the surface',
    what: 'Reads the field values at one point.',
    how: [
      'Click the 3D surface, or use the Probe station slider and press Probe.',
      'The floating card and the readings table show every available field (p, |U|, T, and case fields).',
      'Press × on the card to clear it.',
    ],
  },
  {
    id: 'station',
    area: 'lab',
    title: 'Probe station x/c',
    what: 'Moves the probe along the chord from leading edge (0) to trailing edge (1).',
    how: ['Drag the slider or use the arrow keys; press Probe to sample the new station.'],
  },
  {
    id: 'export',
    area: 'lab',
    title: 'Export VTP, CSV, probe JSON',
    what: 'Downloads the data behind the view.',
    how: [
      'VTP is the mesh plus fields. CSV is the point table. Probe JSON adds free-stream and probe context.',
      'Probe the surface first to enable the probe JSON export.',
    ],
  },
  {
    id: 'cp-chart',
    area: 'lab',
    title: 'Cp distribution chart',
    what: 'Pressure coefficient (Cp) against chord position (x/c), with a chart summary.',
    how: ['Read Cp on the vertical axis and x/c on the horizontal axis. The source line says whether it is solved or synthetic.'],
    note: 'A completed live job derives Cp from the solved surface pressure; previews use synthetic data.',
  },
  {
    id: 'solver-forces',
    area: 'lab',
    title: 'Solver forces card',
    what: 'Drag, lift, and moment coefficients and forces from a completed solver job.',
    how: ['Appears automatically for a completed job that wrote forces or forceCoeffs data.'],
    note: 'It shows the reference area because a bare Cd from another source may use a different area. Not a code-compliant design.',
  },

  // Analysis cards
  {
    id: 'screening',
    area: 'analysis',
    title: 'Screening forces',
    what: 'A fast q = ½ρV² estimate for foils, buildings, solar arrays, tents, and vegetation.',
    how: [
      'Pick a use case to load its defaults. Set the reference area and the drag/lift coefficients.',
      'Read drag and lift in newtons; the note states the standards boundary.',
    ],
    note: 'Building and solar results need code review; vegetation uses an empirical model. Screening only.',
  },
  {
    id: 'surface-pressure',
    area: 'analysis',
    title: 'Surface pressure',
    what: 'Shows the sign of pressure on flat roofs, walls, and curved Japanese-style roofs.',
    how: ['Pick a surface example, adjust Cp, and read q and the surface pressure. The badge says inward pressure or suction/uplift.'],
    note: 'A flat roof is usually uplift; a steep windward curve can become inward. Use the governing code for design.',
  },
  {
    id: 'panel-flow',
    area: 'analysis',
    title: 'PV/T panel channel',
    what: 'A hydraulic screen for a hybrid solar thermal/electric panel channel.',
    how: ['Choose water or air, then set width, depth, and mean velocity. Read hydraulic diameter, Reynolds number, flow rate, and regime.'],
    note: 'It does not predict electrical or thermal efficiency.',
  },
  {
    id: 'wind-field',
    area: 'analysis',
    title: 'Wind field',
    what: 'A plan-view wind field with rotor markers and RPM, using the wind_field.json schema.',
    how: [
      'Load a wind_field.json (or use the demo), set the rotor radius and tip-speed ratio, and read the field and RPM.',
    ],
    note: 'Screening view only; the Godot terrain and full 3D rotor animation are separate.',
  },

  // Data and truth
  {
    id: 'provenance',
    area: 'data',
    title: 'Provenance line',
    what: 'The small line under the lab that says where the current dataset came from.',
    how: ['Read it before trusting a number: job, NACA, uploaded model, backend dataset, or static demo.'],
  },
  {
    id: 'live-vs-preview',
    area: 'data',
    title: 'Live solve vs synthetic preview',
    what: 'Only a live simpleFoam case is real solver output.',
    how: ['Preview field and NACA/upload scenes are synthetic. Run a live solve when you need solver numbers.'],
  },
  {
    id: 'verified',
    area: 'data',
    title: 'Verified vs screening cases',
    what: 'Verified cases have a recorded evidence file; screening cases do not.',
    how: ['The case menu marks screening cases. Verification records are in docs/evidence.'],
  },
  {
    id: 'reference-area',
    area: 'data',
    title: 'Reference area matters',
    what: 'A force coefficient is only comparable when its reference area is known.',
    how: ['Check the area shown next to any Cd, and use the same area when comparing sources.'],
  },
  {
    id: 'cylinder-gated',
    area: 'data',
    title: 'Why the cylinder is a steady baseline',
    what: 'The cylinder uses an infinite-span 2D model, and the app can now run URANS (pimpleFoam + k-omega SST). On the coarse mesh it still settles to a symmetric wake: time-mean Cd ≈ 0.59.',
    how: [
      'Steady RANS gave Cd ≈ 0.60 (coarse) to ≈ 0.35 (medium); URANS coarse gave ≈ 0.59 with no shedding (Cl ≈ 0).',
      'The remaining gap is mesh resolution: the coarse mesh damps shedding. A medium/fine wall-resolved mesh (or DES/LES) is needed before the 1.2 target can pass.',
    ],
    note: 'So the cylinder is a baseline, not a pass, and generic STL stays gated. See docs/EXTERNAL-AERO-VALIDATION.md.',
  },

  // Backend and offline
  {
    id: 'connect',
    area: 'backend',
    title: 'Connect a local backend',
    what: 'Turns on live solving by reaching the local OpenFOAM service.',
    how: ['Press Connect local backend and allow local-network access if prompted. The pill turns green when /api/health answers.'],
  },
  {
    id: 'restart',
    area: 'backend',
    title: 'Saved jobs after a restart',
    what: 'Completed jobs are now persisted, so their status, analysis, and surface stay reachable after the backend restarts.',
    how: ['Reopen with ?job=<id>. Jobs that were running during a restart are marked stopped; run them again.'],
    note: 'Old jobs are still pruned by count and age (defaults: 32 jobs, a few days).',
  },
  {
    id: 'connection-lost',
    area: 'backend',
    title: 'Connection lost',
    what: 'The browser could not reach the backend while polling.',
    how: ['The job may still be running on the host. Press Reconnect to retry polling.'],
  },
  {
    id: 'remote',
    area: 'backend',
    title: 'Remote and tailnet access',
    what: 'Serving the page and the backend from the same origin avoids cross-origin problems.',
    how: ['Use the same host for the page and /api, or allow the page origin in the backend CORS configuration.'],
  },

  // Hydro page
  {
    id: 'hydro-presets',
    area: 'hydro',
    title: 'Hydro presets',
    what: 'One-click starting points for the hydro page.',
    how: ['Press e-Foil Cruiser (20 kt), High-Speed Racing T-Foil (38 kt), or Subsea AUV Hydroplane (15 m depth).'],
  },
  {
    id: 'hydro-sliders',
    area: 'hydro',
    title: 'Speed, angle of attack, depth, span, chord',
    what: 'The inputs to the hydro screening model.',
    how: [
      'Speed sets dynamic pressure; angle of attack sets lift; submergence depth sets the cavitation margin.',
      'Span and chord set the planform area and aspect ratio.',
    ],
  },
  {
    id: 'hydro-cavitation',
    area: 'hydro',
    title: 'Cavitation envelope',
    what: 'Compares the peak suction (−Cp,min) with the cavitation number σ.',
    how: ['Read the badge: green is cavitation-free with a margin; orange means inception. Reduce speed or angle, or increase depth.'],
  },
  {
    id: 'hydro-metrics',
    area: 'hydro',
    title: 'Lift, drag, L/D, σ, peak suction',
    what: 'The headline hydro numbers.',
    how: ['Use the tiles for lift (N and kgf), drag with L/D, cavitation number, and peak suction.'],
    note: 'Screening preview only; the live solver currently runs the bundled 2D channel case, not a 3D hydrofoil mesh.',
  },
  {
    id: 'hydro-chart',
    area: 'hydro',
    title: 'Cp vs cavitation threshold chart',
    what: 'Chordwise pressure with the cavitation limit drawn on it.',
    how: ['Read the upper/lower Cp curves against the dashed limit; the shaded band is below the limit.'],
  },
  {
    id: 'hydro-tiers',
    area: 'hydro',
    title: 'Deployment tiers',
    what: 'The licensing options listed at the bottom of the hydro page.',
    how: ['Community is free in the browser. Custom white-label opens a conversation. Paid automated sweeps are planned, not purchasable yet.'],
  },

  // Keyboard
  {
    id: 'shortcuts',
    area: 'keys',
    title: 'Keyboard shortcuts',
    what: 'Most tools also work without a mouse.',
    how: [
      'Esc closes the sidebar. Tab/Enter activate buttons, links, and file drop zones.',
      'On the 3D canvas: arrow keys orbit, + / − zoom, R resets.',
      'On sliders: arrow keys step the value.',
      'On the Overview / 3D Lab tabs: arrow keys switch tabs.',
    ],
  },

  // Troubleshooting
  {
    id: 'ts-solver',
    area: 'help',
    title: 'The solve button only gives a preview',
    what: 'No full solver was detected.',
    how: ['Start the OpenFOAM backend, then press Connect/Retry. Preview field is expected on a static host.'],
  },
  {
    id: 'ts-viewer',
    area: 'help',
    title: 'The 3D viewer is slow or failed',
    what: 'The VTK bundle is large and loads on demand.',
    how: ['Wait for “Still loading…” or press Reload. Open the 3D Lab only when you need the scientific viewer.'],
  },
  {
    id: 'ts-model',
    area: 'help',
    title: 'A model will not validate',
    what: 'Only STL and OBJ are checked, and the mesh must be watertight.',
    how: ['Export STL/OBJ, connect the backend, and re-upload. The status tells you open or non-manifold edges.'],
  },
  {
    id: 'ts-job',
    area: 'help',
    title: 'A saved job link says it is unavailable',
    what: 'The job was pruned or predates persistence.',
    how: ['Run a new solve. Completed jobs are now reloaded after a restart, but old ones are still pruned by count and age.'],
  },
];

export function GuideSection() {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ITEMS;
    return ITEMS.filter((item) =>
      [item.title, item.what, item.note, ...item.how]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
        .includes(q),
    );
  }, [query]);

  const byArea = useMemo(() => {
    const map = new Map<string, GuideItem[]>();
    for (const item of filtered) {
      const list = map.get(item.area) ?? [];
      list.push(item);
      map.set(item.area, list);
    }
    return map;
  }, [filtered]);

  return (
    <section id="guide" className="guide-section" aria-labelledby="guide-title">
      <header className="guide-header">
        <p className="guide-eyebrow">Field manual</p>
        <h2 id="guide-title" className="guide-title">How to use every tool</h2>
        <p className="guide-intro">
          A single reference for every control and card in FOIL.CFD. Each entry says what
          the tool does, how to use it, and where its limits are. Filter by name, or
          jump to an area below.
        </p>
        <label className="guide-filter">
          <span>Filter the guide</span>
          <input
            type="search"
            value={query}
            placeholder="e.g. probe, cavitation, export, job"
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Filter the guide"
          />
        </label>
        <nav className="guide-chips" aria-label="Guide areas">
          {AREAS.map((area) => (
            <a key={area.id} href={`#guide-${area.id}`} className="guide-chip">
              {area.title}
            </a>
          ))}
        </nav>
      </header>

      {AREAS.map((area) => {
        const items = byArea.get(area.id);
        if (!items || items.length === 0) return null;
        return (
          <div key={area.id} id={`guide-${area.id}`} className="guide-area">
            <div className="guide-area-head">
              <h3 className="guide-area-title">{area.title}</h3>
              <p className="guide-area-blurb">{area.blurb}</p>
            </div>
            <div className="guide-grid">
              {items.map((item) => (
                <article key={item.id} className="guide-item">
                  <h4 className="guide-item-title">{item.title}</h4>
                  <p className="guide-what">{item.what}</p>
                  <p className="guide-how-label">How to use</p>
                  <ol className="guide-how">
                    {item.how.map((step) => (
                      <li key={step}>{step}</li>
                    ))}
                  </ol>
                  {item.note && <p className="guide-note">{item.note}</p>}
                </article>
              ))}
            </div>
          </div>
        );
      })}

      {filtered.length === 0 && (
        <p className="guide-empty" role="status">
          No tools match “{query}”. Try a shorter word.
        </p>
      )}

      <p className="guide-footer">
        The in-lab quick glossary is under “What am I looking at?” in the 3D Lab.
        The long-form citations and validation notes live in the README and
        docs/EXTERNAL-AERO-VALIDATION.md.
      </p>
    </section>
  );
}
