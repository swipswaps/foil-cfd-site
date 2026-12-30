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
    blurb: 'The quick start, two views, sidebar, and solver status pill.',
  },
  {
    id: 'run',
    title: 'Run it locally',
    blurb: 'Make the solver reachable from the page in one command.',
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
    id: 'concepts',
    title: 'Concepts and units',
    blurb: 'What Cd, Cl, Re, q∞, Cp, St, URANS, and y+ mean.',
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
    id: 'quickstart',
    area: 'start',
    title: 'Quick start panel',
    what: 'One copyable command, three browser actions, and a disclosure listing where every EVENT / ERROR / SYSTEM / APP message appears.',
    how: [
      'Press Copy command, run it on the host, and open the printed http://127.0.0.1:4174/foil-cfd-site/ URL (or let --open open it).',
      'Open Solver & report → Arbitrary STL/OBJ 3D GCI, upload a closed STL/OBJ, and press Run STL/OBJ 3D GCI.',
      'Expand “Where every message appears” to see the launcher log path, job watcher, evidence recorder and finite-wing watcher commands.',
    ],
    note: 'The launcher prints labeled EVENT, ERROR, SYSTEM and APP JSON lines and mirrors them to logs/local-stack-<utc>-<pid>.jsonl.',
  },
  {
    id: 'views',
    area: 'start',
    title: 'Overview and 3D Lab tabs',
    what: 'Two views of the same model. Overview is the lightweight scene; 3D Lab is the scientific viewer with VTK, probing, charts, and exports.',
    how: [
      'Use the Overview / 3D Lab tabs at the top, or the “Open 3D CFD Lab” link, to switch. The Lab loads on first use, then stays warm.',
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
      'If it is not ready, press the status action (“Connect local backend” on a public page, “Retry” locally). Open “Technical details” for connection and solver diagnostics.',
    ],
  },
  {
    id: 'deliverable-e-foil',
    area: 'start',
    title: 'Deliverable: e-foil concept screen',
    what: 'A four-step path from a craft brief to a reproducible screening report.',
    how: [
      'Open hydro.html and choose the e-Foil Cruiser template. Set craft mass, speed range, depth, water temperature, salinity, span, chord, and angle of attack.',
      'Review the operating envelope table and export its CSV. Open the Solver & report step to download the HTML report and JSON manifest.',
      'Press Open 3D Lab with study inputs to see the delta against the fixed verified 3D case, then run the live solve if the local OpenFOAM backend is ready.',
    ],
    note: 'Screening evidence only; the fixed solver case does not inherit your geometry. Structural and cavitation checks are out of scope.',
  },
  {
    id: 'deliverable-racing',
    area: 'start',
    title: 'Deliverable: racing foil trade study',
    what: 'Compare high-speed lift, drag, and cavitation margin before committing to a foil.',
    how: [
      'Choose the High-Speed Racing T-Foil template, then set a speed range and AoA sweep.',
      'Export the operating envelope CSV and screening report; mark points where cavitation inception appears or lift is below target.',
      'Use the confirmed points as candidates for a high-fidelity solver and model-test correlation.',
    ],
    note: 'The steady screening model cannot predict unsteady cavity dynamics, ventilation, or control stability.',
  },
  {
    id: 'deliverable-auv',
    area: 'start',
    title: 'Deliverable: AUV hydroplane screen',
    what: 'Screen a low-speed subsea hydroplane and document its assumptions.',
    how: [
      'Choose the Subsea AUV Hydroplane template and set depth, water temperature, salinity, span, chord, and AoA.',
      'Read Reynolds number and cavitation number beside lift and drag; export the envelope and manifest.',
      'Treat the verified NACA 0012 solver case as reference evidence only until a low-Reynolds transition case is validated.',
    ],
    note: 'Low-Re transition and roughness are not modelled by the current k-epsilon wing case.',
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
    what: 'Loads your own model (STL, OBJ, GLTF, GLB, PLY, FBX, DAE, 3MF, WRL, STEP, STP) into the scene.',
    how: [
      'Drag a file onto the drop zone, or click it to choose a file (max 50 MB).',
      'After loading, the status line shows the file. Press Reset to return to the default airfoil.',
      'STEP/STP files are tessellated locally in the browser with OpenCASCADE WebAssembly; a large CAD file can take several seconds.',
      'While loading, the drop zone shows percent/elapsed/ETA and the What\'s really happening panel prints the current stage plus visible EVENT / SYSTEM / ERROR lines; failures and the 120 s timeout appear verbatim.',
      'For STL/OBJ, its SHA-256 is matched against completed solved jobs; a match loads per-model OpenFOAM streamlines into the hero.',
    ],
    note: 'Watertightness is checked for STL and OBJ only, and only when the backend is connected. The optional SketchForge-3D CAD editor is not required for STEP preview; STEP preview streamlines remain reference/potential unless an STL/OBJ job matches.',
  },
  {
    id: 'flow',
    area: 'sidebar',
    title: 'Flow streamlines',
    what: 'Toggles the streamline/particle overlay around the object.',
    how: [
      'Turn it On to show coherent streamlines with moving particles, Off for the model alone.',
      '3DBenchy uses the solved OpenFOAM level-3 streamlines; uploaded STL/OBJ models match completed solved jobs by SHA-256 for per-model solved streamlines.',
      'Other/NACA models without a matched solved job use potential-flow streamlines; rotate the object to change its angle to the wind; open the 3D Lab for measured field slices.',
    ],
    note: 'Solved overlays are CFD; unmatched/NACA overlays are potential-flow illustrations and are labelled as such.',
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
      'On a public static page the sidebar shows “Connect local backend” first. After connecting, press “Run live solve” (solver available) or “Preview field” (synthetic preview).',
      'A live solve queues, meshes, solves, then post-processes. Watch the job steps and telemetry below the button while it runs.',
    ],
    note: 'External bluff-body and hydrofoil cases use snappyHexMesh and take several minutes; the 2D channel case is about 30 seconds.',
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
      'On the host with Docker, run bash scripts/start-local.sh --open: it starts the backend via Docker if down, builds same-origin, serves the app, and opens the browser.',
      'Manual alternative: docker compose up --build -d, then bash scripts/serve-local.sh --build --port 4174 and open its URL.',
      'If you open the app another way, press Connect again and allow local-network access when the browser asks.',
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
    how: [
      'Recommended: on the host run bash scripts/start-local.sh --open and use the http://127.0.0.1:4174 URL it opens (same origin, no CORS).',
      'Otherwise press Connect local backend and allow local-network access if prompted. The pill turns green when /api/health answers.',
    ],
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
    id: 'hydro-intent',
    area: 'hydro',
    title: 'Intent guide (multiple choice)',
    what: 'Three clarification questions deduce the template, the decision the study must settle, and the next deliverable.',
    how: [
      'Answer: what you are designing, what decision the study must settle, and what deliverable you need.',
      'Read the Deduced intent panel: it picks the highest cavitation-safe speed, best non-cavitating L/D, whole-envelope clearance, or solver geometry fit.',
      'Press the recommended action (Compute envelope or Open preflight & 3D Lab); change any radio button to re-deduce.',
    ],
    note: 'Deduction is screening guidance only; it does not remove the simulation and certification limits.',
  },
  {
    id: 'hydro-gci',
    area: 'hydro',
    title: 'Mesh convergence (GCI)',
    what: 'Runs three nested meshes for the current geometry and reports order p, GCI fine %, extrapolated Cd, and asymptotic ratio, or an honest inconclusive warning.',
    how: [
      'Open Solver & report and press Run GCI (3 meshes).',
      'On the light/preview backend the result is labelled Synthetic preview · not OpenFOAM; on the host it runs blockMesh, snappyHexMesh, checkMesh and simpleFoam on levels 1-3.',
      'Read warnings; change geometry or iteration count and rerun if the asymptotic range check fails.',
    ],
    note: 'GCI checks discretization sensitivity only; it does not validate turbulence, cavitation, or geometry.',
  },
  {
    id: 'hydro-trade',
    area: 'hydro',
    title: 'Trade-study comparison (2C)',
    what: 'Compares saved design candidates across envelope clearance, best L/D, max safe speed, lift target, and GCI.',
    how: [
      'In Solver & report name the design and press Save design to trade study, then vary span, chord, pitch, or use-case and save another.',
      'Open Trade-study comparison (2C) for best markers, the best-L/D chart, Load/Remove actions, and Export comparison CSV/HTML/JSON.',
    ],
    note: 'Saved candidates are screening designs; solver coefficients are attached only by a completed GCI/job run.',
  },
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
    note: 'Screening preview only; the live OpenFOAM solver runs the bundled 3D NACA 0012 hydrofoil case (1 m chord, 2 m span, 4° pitch) by default.',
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

  // Start here — page chrome
  {
    id: 'navbar',
    area: 'start',
    title: 'Top navigation',
    what: 'The persistent bar with the menu (☰), the brand, and links to Start, Lab, Demos, Guide, Projects, README, and GitHub.',
    how: ['Use it to jump between sections. On any screen the ☰ opens the sidebar.'],
  },
  {
    id: 'footer',
    area: 'start',
    title: 'Footer and support',
    what: 'The GitHub link and the voluntary support links (Cash App, PayPal).',
    how: ['Open GitHub for source and issues. Support links are donations, not a purchase or a support contract.'],
  },
  {
    id: 'readme-projects',
    area: 'start',
    title: 'README and project showcase',
    what: 'The in-app README renders README.md directly from the repo at build time (headings, tables, links, evidence images, and copy buttons for every code block), plus the related CFD/3D project cards.',
    how: [
      'Use the “On this page” table of contents to jump to Where we are now, How we got here, How to use, Exactly how to use, or Troubleshooting.',
      'Code blocks have a Copy code button; media and evidence images resolve inside the app; repo-only paths link to GitHub.',
    ],
  },

  // Run it locally
  {
    id: 'serve-local',
    area: 'run',
    title: 'Start the local stack (recommended)',
    what: 'Checks or starts the OpenFOAM backend, builds same-origin, serves the app and /api on one origin, opens the browser, and streams EVENT / ERROR / SYSTEM / APP JSONL (also written to logs/local-stack-<utc>-<pid>.jsonl).',
    how: [
      'On the host with Docker, run: bash scripts/start-local.sh --open',
      'Open the printed URL (http://127.0.0.1:4174/foil-cfd-site/). The status pill should turn green.',
      'Use --check for a non-interactive startup check, --port N to choose a port, --no-build to reuse dist/, and --no-start-backend when you manage Docker yourself.',
      'Lower-level alternative: bash scripts/serve-local.sh --build --port 4174.',
    ],
    note: 'GitHub Pages is static-only; a public HTTPS page cannot call a local http solver. Use start-local.sh or a tailnet HTTPS proxy.',
  },
  {
    id: 'same-origin',
    area: 'run',
    title: 'Why same origin matters',
    what: 'A page and its API on the same scheme, host, and port avoid cross-origin restrictions.',
    how: [
      'If the page is https and the API is http loopback, the browser blocks it (mixed content) and may require local-network permission.',
      'start-local.sh (and the lower-level serve-local.sh) remove both problems by serving the page and /api from the same http origin.',
    ],
  },
  {
    id: 'backend-statuses',
    area: 'run',
    title: 'Reading the status pill',
    what: 'The pill reports probing, online, or offline, and whether the full solver is available.',
    how: [
      'Ready/green means /api/health answered with the foil/OpenFOAM shape.',
      'Open “Technical details” under the pill for the connection state and the probe reason.',
      'Retry re-probes; “Connect local backend” is offered on a public page.',
    ],
  },
  {
    id: 'ports',
    area: 'run',
    title: 'Ports and backends',
    what: 'The OpenFOAM backend listens on 8002; the light FastAPI backend uses 8000.',
    how: [
      'The page probes 8000 and 8002, then its own origin.',
      'Override the proxy target with --api http://HOST:PORT.',
    ],
  },

  // Concepts and units
  {
    id: 'cd',
    area: 'concepts',
    title: 'Cd — drag coefficient',
    what: 'Drag force divided by dynamic pressure and a reference area: Cd = Fd / (q∞·A).',
    how: ['Compare Cd only when the reference area matches. Lower is better for a given shape.'],
  },
  {
    id: 'cl',
    area: 'concepts',
    title: 'Cl — lift coefficient',
    what: 'Lift force divided by dynamic pressure and the reference area.',
    how: ['The sign depends on the lift axis. In this lab lift is vertical (z).'],
  },
  {
    id: 're',
    area: 'concepts',
    title: 'Re — Reynolds number',
    what: 'The ratio of inertial to viscous forces: Re = U·L/ν.',
    how: ['It sets the flow regime. The cylinder target is Re≈1e5; the building case runs at 10 m/s.'],
  },
  {
    id: 'q',
    area: 'concepts',
    title: 'q∞ — dynamic pressure',
    what: 'The kinetic pressure of the free stream: q∞ = ½·ρ·U².',
    how: ['Forces scale with q∞; doubling the speed quadruples the force.'],
  },
  {
    id: 'cp',
    area: 'concepts',
    title: 'Cp — pressure coefficient',
    what: 'A dimensionless surface pressure: Cp = (p − p∞) / q∞.',
    how: ['Negative Cp is suction (uplift); positive Cp is inward pressure.'],
  },
  {
    id: 'st',
    area: 'concepts',
    title: 'St — Strouhal number',
    what: 'The dimensionless shedding frequency: St = f·D/U (about 0.2 for a cylinder).',
    how: ['It tells you how many wake cycles a URANS run must cover to time-average Cd.'],
  },
  {
    id: 'urans',
    area: 'concepts',
    title: 'URANS, DES, and LES',
    what: 'Unsteady RANS (URANS) averages turbulence but resolves the large unsteady wake; DES and LES resolve more of the eddies.',
    how: ['URANS is the first step for a shedding body; the cylinder path now runs it (pimpleFoam + k-omega SST).'],
  },
  {
    id: 'yplus',
    area: 'concepts',
    title: 'y+ — wall distance',
    what: 'A dimensionless distance from the wall that decides whether wall functions or a resolved boundary layer are valid.',
    how: ['For wall-function RANS, keep y+ in the log-law range; a wall-resolved run needs y+ ≈ 1.'],
  },

  // 3D Lab — chrome
  {
    id: 'coach',
    area: 'lab',
    title: 'First-run getting-started card',
    what: 'The dismissible card at the top of the lab that names the three core actions.',
    how: ['Read Orbit, Probe, and Field; press “Got it” to hide it. Dismissal is remembered per browser.'],
  },
  {
    id: 'lab-status',
    area: 'lab',
    title: 'Lab solver status',
    what: 'The status shown in the lab header, separate from the global pill.',
    how: ['It mirrors the connection: solver ready, preview only, or offline. Check it before starting a solve.'],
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
        <p className="guide-demo">
          <a
            href={`${import.meta.env.BASE_URL}media/foil-cfd-demo-live-solve.mp4`}
            target="_blank"
            rel="noreferrer"
          >
            ▶ Watch the live-solve walkthrough (95 s)
          </a>
          {' · '}
          <a
            href={`${import.meta.env.BASE_URL}media/foil-cfd-demo-guide.mp4`}
            target="_blank"
            rel="noreferrer"
          >
            Guide tour (14 s)
          </a>
          {' · '}
          <a href="#media">
            ▶ All demos + 3D file player
          </a>
        </p>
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
