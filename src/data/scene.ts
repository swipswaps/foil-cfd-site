import type * as THREE from 'three';

export interface FlowSphere {
  center: THREE.Vector3;
  radius: number;
  halfExtents?: THREE.Vector3;
}

export type SceneContent =
  | { kind: 'default'; token: number }
  | { kind: 'naca'; code: string; token: number }
  | {
      kind: 'model';
      object: THREE.Object3D;
      filename: string;
      filesize: number;
      sphere: FlowSphere;
      flowUrl?: string;
      flowJobId?: string;
      flowSource?: string;
      token: number;
    };
