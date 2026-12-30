import * as THREE from 'three';
import type { FlowSphere } from '../data/scene';

type LoaderFactory = () => Promise<new () => {
  load: (
    url: string,
    onLoad: (result: unknown) => void,
    onProgress?: (evt: ProgressEvent) => void,
    onError?: (err: unknown) => void
  ) => void;
}>;

const LOADERS: Record<string, LoaderFactory> = {
  stl: () => import('three/examples/jsm/loaders/STLLoader.js').then((m) => m.STLLoader as never),
  obj: () => import('three/examples/jsm/loaders/OBJLoader.js').then((m) => m.OBJLoader as never),
  gltf: () => import('three/examples/jsm/loaders/GLTFLoader.js').then((m) => m.GLTFLoader as never),
  glb: () => import('three/examples/jsm/loaders/GLTFLoader.js').then((m) => m.GLTFLoader as never),
  ply: () => import('three/examples/jsm/loaders/PLYLoader.js').then((m) => m.PLYLoader as never),
  fbx: () => import('three/examples/jsm/loaders/FBXLoader.js').then((m) => m.FBXLoader as never),
  dae: () => import('three/examples/jsm/loaders/ColladaLoader.js').then((m) => m.ColladaLoader as never),
  '3mf': () => import('three/examples/jsm/loaders/3MFLoader.js').then((m) => m.ThreeMFLoader as never),
  wrl: () => import('three/examples/jsm/loaders/VRMLLoader.js').then((m) => m.VRMLLoader as never),
};

const STEP_EXTENSIONS = new Set(['step', 'stp']);
const SUPPORTED_FORMATS = [...Object.keys(LOADERS), 'step', 'stp'];

export const MODEL_ACCEPT =
  '.stl,.obj,.gltf,.glb,.ply,.fbx,.dae,.3mf,.wrl,.step,.stp,' +
  'model/stl,model/gltf-binary,model/gltf+json,model/step,model/stp,application/step,application/octet-stream';

const MAX_BYTES = 50 * 1024 * 1024;

export interface ModelLoadProgress {
  stage: string;
  message: string;
  elapsed_ms: number;
}

export function disposeObject(obj: THREE.Object3D) {
  obj.traverse((child) => {
    const c = child as THREE.Mesh;
    if (c.isMesh) {
      c.geometry?.dispose();
      const mat = c.material;
      if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
      else mat?.dispose();
    }
  });
}

export async function loadModelFile(
  file: File,
  onProgress?: (progress: ModelLoadProgress) => void,
): Promise<{
  object: THREE.Object3D;
  sphere: FlowSphere;
}> {
  const started = performance.now();
  const ext = (file.name.split('.').pop() || '').toLowerCase();
  const report = (stage: string, message: string, elapsedMs?: number) => {
    onProgress?.({
      stage,
      message,
      elapsed_ms: elapsedMs ?? Math.round(performance.now() - started),
    });
  };
  const isStep = STEP_EXTENSIONS.has(ext);
  const factory = LOADERS[ext];
  report('file', `reading ${file.name} (${(file.size / 1024).toFixed(1)} KB, .${ext})`);
  if (!factory && !isStep) {
    const message = `.${ext} not supported. Use: ${SUPPORTED_FORMATS.map((k) => '.' + k).join(', ')}`;
    report('error', message);
    throw new Error(message);
  }
  if (file.size > MAX_BYTES) {
    const message = `File too large (${(file.size / 1024 / 1024).toFixed(1)} MB > 50 MB)`;
    report('error', message);
    throw new Error(message);
  }

  let result: unknown;
  if (isStep) {
    const { loadStepObject } = await import('./stepLoader');
    report('step', 'reading file bytes for local OpenCASCADE WebAssembly tessellation');
    const buffer = await file.arrayBuffer();
    result = await loadStepObject(buffer, onProgress);
  } else {
    report('parse', `parsing .${ext} with Three.js loader in the browser`);
    const Loader = await factory!();
    const url = URL.createObjectURL(file);
    try {
      result = await new Promise<unknown>((resolve, reject) => {
        try {
          const loader = new Loader();
          loader.load(url, resolve, undefined, reject);
        } catch (e) {
          reject(e);
        }
      });
    } finally {
      URL.revokeObjectURL(url);
    }
    report('parse', `.${ext} loader returned geometry`);
  }

  report('geometry', 'building Three.js object, bounding box and flow sphere');
  const group = new THREE.Group();
  let added: THREE.Object3D;

  if (result instanceof THREE.BufferGeometry) {
    const geom = result;
    if (!geom.attributes.position) throw new Error('Model has no position data');
    const mat = new THREE.MeshStandardMaterial({
      color: 0x00A8E8,
      metalness: 0.45,
      roughness: 0.45,
      side: THREE.DoubleSide,
    });
    added = new THREE.Mesh(geom, mat);
  } else if (
    result &&
    typeof result === 'object' &&
    'scene' in (result as Record<string, unknown>)
  ) {
    added = (result as { scene: THREE.Object3D }).scene;
  } else if (result instanceof THREE.Object3D) {
    added = result;
  } else {
    throw new Error('Unexpected loader result');
  }

  group.add(added);

  const box = new THREE.Box3().setFromObject(group);
  if (box.isEmpty() || !isFinite(box.min.x)) {
    throw new Error('Model bounding box is invalid');
  }

  const size = new THREE.Vector3();
  box.getSize(size);
  const maxDim = Math.max(size.x, size.y, size.z) || 1;
  const scale = 2.5 / maxDim;
  group.scale.setScalar(scale);

  group.updateMatrixWorld(true);
  const box2 = new THREE.Box3().setFromObject(group);
  const center = new THREE.Vector3();
  box2.getCenter(center);
  group.position.sub(center);

  group.updateMatrixWorld(true);
  const finalBox = new THREE.Box3().setFromObject(group);
  const sphere = new THREE.Sphere();
  finalBox.getBoundingSphere(sphere);
  const halfExtents = new THREE.Vector3();
  finalBox.getSize(halfExtents);
  halfExtents.multiplyScalar(0.5);
  report(
    'fit',
    `normalized ${file.name}: max dimension ${maxDim.toFixed(4)} -> 2.5 scene units; radius ${sphere.radius.toFixed(3)}`,
  );

  return {
    object: group,
    sphere: {
      center: sphere.center.clone(),
      radius: Math.max(sphere.radius, 0.4),
      halfExtents: halfExtents.clone(),
    },
  };
}
