declare module 'occt-import-js' {
  interface OcctAttributes {
    position?: { array?: number[] };
    normal?: { array?: number[] };
  }
  interface OcctIndex {
    array?: number[];
  }
  interface OcctMesh {
    name?: string;
    color?: number[];
    attributes?: OcctAttributes;
    index?: OcctIndex;
  }
  interface OcctResult {
    success: boolean;
    root?: unknown;
    meshes: OcctMesh[];
  }
  interface OcctModule {
    ReadStepFile(content: Uint8Array, params: unknown): OcctResult;
  }
  interface OcctOptions {
    locateFile?: (path: string, prefix?: string) => string;
  }
  export default function occtimportjs(options?: OcctOptions): Promise<OcctModule>;
}
