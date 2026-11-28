// Nivel de un daño para el color: la gravedad si viene; si no (casi siempre null), por el tipo.
const BY_TYPE = { broken_part: 'high', crack: 'high', dent: 'medium' };
export const damageLevel = (damage) => (['low', 'medium', 'high'].includes(damage.severity)
  ? damage.severity : BY_TYPE[damage.type] ?? 'low');
export const LEVEL_COLORS = { low: '#f6d000', medium: '#e8892b', high: '#d64040' };

// Dónde va el punto de cada pieza en el coche 3D (Car3D). Ejes: el morro hacia +X, arriba +Y, el lado derecho hacia +Z.
export const ANCHORS = {
  front_bumper: [2.18, 0.48, 0], rear_bumper: [-2.2, 0.5, 0], hood: [1.55, 0.96, 0], roof: [-0.2, 1.47, 0],
  trunk: [-1.95, 1.0, 0], windshield: [0.82, 1.22, 0], rear_window: [-1.32, 1.24, 0],
  front_left_fender: [1.45, 0.78, -0.88], front_right_fender: [1.45, 0.78, 0.88],
  front_left_door: [0.35, 0.8, -0.9], front_right_door: [0.35, 0.8, 0.9],
  rear_left_door: [-0.62, 0.8, -0.9], rear_right_door: [-0.62, 0.8, 0.9],
  rear_left_quarter: [-1.55, 0.82, -0.88], rear_right_quarter: [-1.55, 0.82, 0.88],
  left_mirror: [0.72, 1.06, -1.05], right_mirror: [0.72, 1.06, 1.05],
  front_left_wheel: [1.3, 0.36, -0.98], front_right_wheel: [1.3, 0.36, 0.98],
  rear_left_wheel: [-1.3, 0.36, -0.98], rear_right_wheel: [-1.3, 0.36, 0.98],
  headlight_left: [2.12, 0.74, -0.55], headlight_right: [2.12, 0.74, 0.55],
  taillight_left: [-2.17, 0.84, -0.58], taillight_right: [-2.17, 0.84, 0.58],
};
export const hasAnchor = (damage) => Boolean(ANCHORS[damage.part]);

// Las posiciones están medidas sobre la berlina; el compacto es más corto y el SUV, más alto y ancho.
const BODY_SCALE = { hatchback: [0.92, 1.0, 0.98], sedan: [1, 1, 1], suv: [1.02, 1.18, 1.06] };
export function anchorFor(part, body) {
  const [sx, sy, sz] = BODY_SCALE[body] ?? BODY_SCALE.hatchback;
  const [x, y, z] = ANCHORS[part];
  return [x * sx, y * sy, z * sz];
}
