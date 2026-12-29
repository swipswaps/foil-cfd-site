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

const STEP_PARAMS = {
  linearUnit: 'millimeter',
  linearDeflectionType: 'bounding_box_ratio',
  linearDeflection: 0.005,
  angularDeflection: 0.6,
};

const ctx = globalThis as unknown as {
  onmessage: ((event: MessageEvent<StepRequest>) => void) | null;
  postMessage: (message: StepWorkerResponse | { error: string }, transfer?: Transferable[]) => void;
};

ctx.onmessage = async (event) => {
  try {
    const occt = await occtimportjs({
      locateFile: (path: string) => (path.endsWith('.wasm') ? occtWasmUrl : path),
    });
    const result = occt.ReadStepFile(new Uint8Array(event.data.buffer), STEP_PARAMS);
    if (!result.success) throw new Error('STEP importer reported failure');

    const meshes: StepMeshPayload[] = [];
    const transfer: Transferable[] = [];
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
    }
    if (meshes.length === 0) throw new Error('STEP file contains no renderable mesh');
    ctx.postMessage({ success: true, meshes }, transfer);
  } catch (error) {
    ctx.postMessage({ error: error instanceof Error ? error.message : 'STEP import failed' });
  }
};
