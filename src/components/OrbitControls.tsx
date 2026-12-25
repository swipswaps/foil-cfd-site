import { useEffect, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import { OrbitControls as ThreeOrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

interface Props {
  enableDamping?: boolean;
  enablePan?: boolean;
  minDistance?: number;
  maxDistance?: number;
}

export function OrbitControls({
  enableDamping = true,
  enablePan = true,
  minDistance,
  maxDistance,
}: Props) {
  const camera = useThree((state) => state.camera);
  const gl = useThree((state) => state.gl);
  const invalidate = useThree((state) => state.invalidate);
  const controlsRef = useRef<ThreeOrbitControls | null>(null);

  useEffect(() => {
    const controls = new ThreeOrbitControls(camera, gl.domElement);
    controls.enableDamping = enableDamping;
    controls.enablePan = enablePan;
    if (minDistance != null) controls.minDistance = minDistance;
    if (maxDistance != null) controls.maxDistance = maxDistance;
    controlsRef.current = controls;

    const onChange = () => invalidate();
    controls.addEventListener('change', onChange);
    controls.update();
    return () => {
      controls.removeEventListener('change', onChange);
      controls.dispose();
      controlsRef.current = null;
    };
  }, [camera, gl.domElement, invalidate, enableDamping, enablePan, minDistance, maxDistance]);

  useFrame(() => {
    controlsRef.current?.update();
  });

  return null;
}
