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

export async function loadStepObject(buffer: ArrayBuffer): Promise<THREE.Group> {
  const worker = new Worker(new URL('./stepWorker.ts', import.meta.url), { type: 'module' });
  try {
    const response = await new Promise<StepWorkerSuccess | StepWorkerError>((resolve, reject) => {
      worker.onmessage = (event) => resolve(event.data as StepWorkerSuccess | StepWorkerError);
      worker.onerror = (event) => reject(new Error(event.message || 'STEP worker failed'));
      worker.postMessage({ buffer }, [buffer]);
    });
    if ('error' in response) throw new Error(response.error);
    if (!response.success || response.meshes.length === 0) {
      throw new Error('STEP file could not be tessellated');
    }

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
    return group;
  } finally {
    worker.terminate();
  }
}
