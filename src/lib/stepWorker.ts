import occtimportjs from 'occt-import-js';
import occtWasmUrl from 'occt-import-js/dist/occt-import-js.wasm?url';

interface StepRequest {
  buffer: ArrayBuffer;
}

interface StepMeshPayload {
  name: string;
  color: number[] | null;
  positions: Float32Array;
  normals: Float32Array;
  indices: Uint32Array;
}

interface StepWorkerResponse {
  success: boolean;
  meshes: StepMeshPayload[];
}

interface StepWorkerProgress {
  stage: string;
  message: string;
}

const STEP_PARAMS = {
  linearUnit: 'millimeter',
  linearDeflectionType: 'bounding_box_ratio',
  linearDeflection: 0.005,
  angularDeflection: 0.6,
};

const ctx = globalThis as unknown as {
  onmessage: ((event: MessageEvent<StepRequest>) => void) | null;
  postMessage: (message: StepWorkerResponse | { error: string } | StepWorkerProgress, transfer?: Transferable[]) => void;
};

ctx.onmessage = async (event) => {
  let byteLength = 0;
  try {
    byteLength = event.data.buffer.byteLength;
    ctx.postMessage({
      stage: 'worker',
      message: `STEP worker received ${(byteLength / 1024).toFixed(1)} KB; loading OpenCASCADE WebAssembly`,
    });
    const occt = await occtimportjs({
      locateFile: (path: string) => (path.endsWith('.wasm') ? occtWasmUrl : path),
    });
    ctx.postMessage({
      stage: 'read',
      message: `OpenCASCADE WebAssembly ready; tessellating ${(byteLength / 1024).toFixed(1)} KB STEP`,
    });
    const result = occt.ReadStepFile(new Uint8Array(event.data.buffer), STEP_PARAMS);
    if (!result.success) throw new Error('STEP importer reported failure');
    ctx.postMessage({
      stage: 'mesh',
      message: `OpenCASCADE returned ${result.meshes.length} mesh(es); normalising buffers`,
    });

    const meshes: StepMeshPayload[] = [];
    const transfer: Transferable[] = [];
    let triangles = 0;
    for (const mesh of result.meshes) {
      const rawPositions = mesh.attributes?.position?.array;
      const rawIndices = mesh.index?.array;
      if (!rawPositions || !rawIndices || rawPositions.length === 0 || rawIndices.length === 0) continue;
      const rawNormals = mesh.attributes?.normal?.array;
      const positions = new Float32Array(rawPositions);
      const indices = new Uint32Array(rawIndices);
      const normals = rawNormals && rawNormals.length === rawPositions.length
        ? new Float32Array(rawNormals)
        : new Float32Array(0);
      meshes.push({
        name: mesh.name ?? '',
        color: mesh.color && mesh.color.length >= 3 ? mesh.color.slice(0, 3) : null,
        positions,
        normals,
        indices,
      });
      transfer.push(positions.buffer, normals.buffer, indices.buffer);
      triangles += indices.length / 3;
    }
    if (meshes.length === 0) throw new Error('STEP file contains no renderable mesh');
    ctx.postMessage({
      stage: 'mesh',
      message: `STEP tessellation complete: ${meshes.length} mesh(es), ${Math.round(triangles)} triangles`,
    });
    ctx.postMessage({ success: true, meshes }, transfer);
  } catch (error) {
    const message = error instanceof Error ? error.message : 'STEP import failed';
    ctx.postMessage({ error: `STEP worker (${(byteLength / 1024).toFixed(1)} KB): ${message}` });
  }
};
