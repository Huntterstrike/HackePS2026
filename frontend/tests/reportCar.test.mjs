import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { damageSurfacePoint, disposeMeshes, prepareReportCar } from '../src/components/report/carGeometry.js';
import { ANCHORS } from '../src/components/report/damage.js';

test('each report damage marker lands on the bundled reference car', async () => {
  // Only geometry is tested here. The browser decodes the embedded textures.
  globalThis.self = globalThis;
  globalThis.createImageBitmap = async () => ({ width: 1, height: 1 });
  const file = await readFile(new URL('../public/models/family-sedan.glb', import.meta.url));
  const data = file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const { scene } = await loader.parseAsync(data, '');
  const car = prepareReportCar(scene);
  try {
    for (const part of Object.keys(ANCHORS)) {
      const anchor = damageSurfacePoint(car, part);
      assert.ok(anchor?.every(Number.isFinite), part);
      const distance = Math.hypot(...anchor.map((value, index) => value - ANCHORS[part][index]));
      assert.ok(distance < 0.35, part);
      if (part.endsWith('_mirror')) assert.ok(Math.abs(anchor[2]) > 0.87, part);
    }
  } finally {
    disposeMeshes(car);
    delete globalThis.createImageBitmap;
    delete globalThis.self;
  }
});
