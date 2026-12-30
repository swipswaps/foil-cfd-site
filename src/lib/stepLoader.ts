import * as THREE from 'three';

interface StepMeshPayload {
  name: string;
  color: number[] | null;
  positions: Float32Array;
  normals: Float32Array;
  indices: Uint32Array;
}

interface StepWorkerSuccess {
  success: boolean;
  meshes: StepMeshPayload[];
}

interface StepWorkerError {
  error: string;
}

interface StepWorkerProgress {
  stage: string;
  message: string;
}

export interface StepLoadProgress {
  stage: string;
  message: string;
  elapsed_ms: number;
}

const STEP_TIMEOUT_MS = 120_000;

export async function loadStepObject(
  buffer: ArrayBuffer,
  onProgress?: (progress: StepLoadProgress) => void,
): Promise<THREE.Group> {
  const started = performance.now();
  const report = (stage: string, message: string) => {
    onProgress?.({ stage, message, elapsed_ms: Math.round(performance.now() - started) });
  };
  report('worker', 'starting browser STEP worker');
  const worker = new Worker(new URL('./stepWorker.ts', import.meta.url), { type: 'module' });
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const response = await new Promise<StepWorkerSuccess | StepWorkerError>((resolve, reject) => {
      timer = setTimeout(() => {
        const message = `STEP tessellation timed out after ${STEP_TIMEOUT_MS / 1000}s in the browser worker; try a smaller STEP file or simplify the CAD export`;
        report('error', message);
        reject(new Error(message));
      }, STEP_TIMEOUT_MS);
      worker.onmessage = (event) => {
        const data = event.data as StepWorkerSuccess | StepWorkerError | StepWorkerProgress;
        if (data && typeof data === 'object' && 'stage' in data && 'message' in data) {
          report(data.stage, data.message);
          return;
        }
        resolve(data);
      };
      worker.onerror = (event) => {
        const message = event.message || 'STEP worker failed';
        report('error', message);
        reject(new Error(message));
      };
      worker.onmessageerror = () => {
        const message = 'STEP worker message could not be decoded';
        report('error', message);
        reject(new Error(message));
      };
      worker.postMessage({ buffer }, [buffer]);
    });
    if (timer) {
      clearTimeout(timer);
      timer = undefined;
    }
    if ('error' in response) throw new Error(response.error);
    if (!response.success || response.meshes.length === 0) {
      throw new Error('STEP file could not be tessellated');
    }
    report('geometry', `building Three.js geometry from ${response.meshes.length} STEP mesh(es)`);

    const group = new THREE.Group();
    for (const mesh of response.meshes) {
      if (mesh.positions.length === 0 || mesh.indices.length === 0) continue;
      const geometry = new THREE.BufferGeometry();
      geometry.name = mesh.name;
      geometry.setAttribute('position', new THREE.BufferAttribute(mesh.positions, 3));
      if (mesh.normals.length === mesh.positions.length) {
        geometry.setAttribute('normal', new THREE.BufferAttribute(mesh.normals, 3));
      } else {
        geometry.computeVertexNormals();
      }
      geometry.setIndex(new THREE.BufferAttribute(mesh.indices, 1));

      const color = mesh.color
        ? new THREE.Color(mesh.color[0], mesh.color[1], mesh.color[2])
        : new THREE.Color(0x00A8E8);
      const material = new THREE.MeshStandardMaterial({
        color,
        metalness: 0.45,
        roughness: 0.45,
        side: THREE.DoubleSide,
      });
      const object = new THREE.Mesh(geometry, material);
      object.name = mesh.name;
      group.add(object);
    }
    if (group.children.length === 0) throw new Error('STEP file contains no renderable mesh');
    report('geometry', `STEP group built with ${group.children.length} renderable mesh(es)`);
    return group;
  } finally {
    if (timer) clearTimeout(timer);
    worker.terminate();
  }
}
