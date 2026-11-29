import { Box3, Raycaster, Vector3 } from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { ANCHORS } from './damage.js';

const PAINT = { white: 0xe1e5ed, black: 0x242831, grey: 0x68707d, silver: 0xadb6c1, blue: 0x295382,
  red: 0xa72335, green: 0x305948, yellow: 0xd9ad32, orange: 0xce6730, brown: 0x765844, beige: 0xc6b48f };

export async function loadReportCar(color) {
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const { scene } = await loader.loadAsync(import.meta.env.BASE_URL + 'models/family-sedan.glb');
  return prepareReportCar(scene, color);
}

export function prepareReportCar(car, color) {
  // El modelo original mira hacia +Z. El visor usa +X hacia el morro.
  car.rotation.y = Math.PI / 2;
  const bounds = new Box3().setFromObject(car, true);
  const center = bounds.getCenter(new Vector3());
  const scale = 4.4 / (bounds.max.x - bounds.min.x);
  car.scale.setScalar(scale);
  car.position.set(-center.x * scale, -bounds.min.y * scale, -center.z * scale);

  const paint = PAINT[color];
  if (paint !== undefined) {
    car.traverse(({ material }) => {
      if (material?.name !== 'paint' && material?.name !== 'paint_body') return;
      material.map?.image?.close?.();
      material.map?.dispose();
      material.map = null;
      material.color.setHex(paint);
      material.metalness = 0.48;
    });
  }
  car.updateMatrixWorld(true);
  return car;
}

// Punto de un daño encima de la carrocería: se lanza un rayo desde fuera hacia la pieza (desde delante o detrás
// para parachoques y luces, desde arriba para techo, capó, maletero y lunas, y de lado para el resto) y se queda
// justo por fuera del primer impacto.
const FROM_FRONT = /^(front_bumper|headlight)/;
const FROM_REAR = /^(rear_bumper|taillight)/;
const FROM_TOP = /^(hood|roof|trunk|windshield|rear_window)$/;
const surfaceRay = new Raycaster();
export function damageSurfacePoint(car, part) {
  const [x, y, z] = ANCHORS[part];
  const start = FROM_FRONT.test(part) ? [6, y, z] : FROM_REAR.test(part) ? [-6, y, z] : FROM_TOP.test(part) ? [x, 6, z] : [x, y, Math.sign(z) * 6];
  const origin = new Vector3(...start);
  surfaceRay.set(origin, new Vector3(x, y, z).sub(origin).normalize());
  const [hit] = surfaceRay.intersectObject(car, true);
  if (!hit) return null;
  const point = hit.point.add(surfaceRay.ray.direction.clone().multiplyScalar(-0.07));
  return [point.x, point.y, point.z];
}

export function disposeMeshes(group) {
  const materials = new Set();
  const textures = new Set();
  group.traverse((object) => {
    object.geometry?.dispose();
    for (const material of [object.material].flat()) if (material) materials.add(material);
  });
  for (const material of materials) {
    for (const value of Object.values(material)) if (value?.isTexture) textures.add(value);
    material.dispose();
  }
  for (const texture of textures) {
    texture.image?.close?.();
    texture.dispose();
  }
}
