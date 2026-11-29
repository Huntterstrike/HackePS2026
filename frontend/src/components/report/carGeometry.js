import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

// Ejes del informe: morro +X, arriba +Y y lado derecho +Z.
const MODELS = {
  hatchback: { front: 2.02, rear: -1.79, width: 0.81, belt: 0.95, clearance: 0.26, radius: 0.34,
    axles: [1.19, -1.1], cabin: [-1.66, -1.18, 0.35, 0.97], roof: 1.48, doors: [0.66, -0.21, -1.06] },
  sedan: { front: 2.19, rear: -2.19, width: 0.84, belt: 0.96, clearance: 0.28, radius: 0.35,
    axles: [1.32, -1.31], cabin: [-1.67, -0.92, 0.36, 1.06], roof: 1.49, doors: [0.78, -0.14, -1.23] },
  suv: { front: 2.26, rear: -2.16, width: 0.92, belt: 1.13, clearance: 0.35, radius: 0.39,
    axles: [1.37, -1.34], cabin: [-2.06, -1.68, 0.45, 1.12], roof: 1.72, doors: [0.85, -0.18, -1.34] },
};
const PAINT = { white: 0xf2f4f7, black: 0x23262a, grey: 0x777e89, silver: 0xb3bfcb, blue: 0x285ea9,
  red: 0xc13543, green: 0x34604d, yellow: 0xeabf30, orange: 0xe87937, brown: 0x765844, beige: 0xc6b48f };

function interpolate(samples, x) {
  const i = samples.findIndex(([point]) => point >= x);
  if (i <= 0) return samples[i === -1 ? samples.length - 1 : 0][1];
  const [a, lo] = samples[i - 1];
  const [b, hi] = samples[i];
  const t = (x - a) / (b - a);
  return THREE.MathUtils.lerp(lo, hi, t * t * (3 - 2 * t));
}

function surface(rows, columns, point, materialAt = () => 0) {
  const vertices = [];
  const geometry = new THREE.BufferGeometry();
  for (let i = 0; i <= rows; i++) {
    for (let j = 0; j <= columns; j++) vertices.push(...point(i / rows, j / columns));
  }
  const indicesByMaterial = new Map();
  for (let i = 0; i < rows; i++) {
    for (let j = 0; j < columns; j++) {
      const material = materialAt((i + 0.5) / rows, (j + 0.5) / columns);
      if (!indicesByMaterial.has(material)) indicesByMaterial.set(material, []);
      const a = i * (columns + 1) + j;
      const b = a + columns + 1;
      indicesByMaterial.get(material).push(a, a + 1, b, b, a + 1, b + 1);
    }
  }
  const indices = [];
  for (const [material, faces] of indicesByMaterial) {
    geometry.addGroup(indices.length, faces.length, material);
    indices.push(...faces);
  }
  geometry.setIndex(indices);
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.computeVertexNormals();
  return geometry;
}

export function buildReportCar(body, color) {
  const shape = MODELS[body] ?? MODELS.hatchback;
  const { front, rear, width, belt, clearance, radius, axles, cabin, roof, doors } = shape;
  const paint = new THREE.MeshPhysicalMaterial({ color: PAINT[color] ?? 0x8496a9, metalness: 0.42, roughness: 0.3,
    clearcoat: 0.85, clearcoatRoughness: 0.2, side: THREE.DoubleSide });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x293742, metalness: 0.32, roughness: 0.2,
    clearcoat: 0.9, side: THREE.DoubleSide });
  const trim = new THREE.MeshStandardMaterial({ color: 0x171d23, roughness: 0.62, side: THREE.DoubleSide });
  const tyre = new THREE.MeshStandardMaterial({ color: 0x202329, roughness: 0.96 });
  const alloy = new THREE.MeshPhysicalMaterial({ color: 0xc1c6cc, metalness: 0.88, roughness: 0.27 });
  const headlamp = new THREE.MeshStandardMaterial({ color: 0xcfe9f8, emissive: 0xa1cdf7, emissiveIntensity: 0.62, roughness: 0.23 });
  const taillight = new THREE.MeshStandardMaterial({ color: 0xcc1c38, emissive: 0xbf1230, emissiveIntensity: 0.5, roughness: 0.27 });
  const plate = new THREE.MeshStandardMaterial({ color: 0xe4e7ec, roughness: 0.45 });
  const car = new THREE.Group();
  const anchors = {};
  car.userData.anchors = anchors;

  const add = (geometry, material, x = 0, y = 0, z = 0) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    car.add(mesh);
    return mesh;
  };
  const box = (size, material, position, corner = 0.035) => {
    const [x, y, z] = size;
    return add(new RoundedBoxGeometry(x, y, z, 2, Math.min(corner, x / 2, y / 2, z / 2)), material, ...position);
  };
  const line = (points, material, r = 0.011) => {
    const curve = new THREE.CatmullRomCurve3(points.map((v) => new THREE.Vector3(...v)));
    add(new THREE.TubeGeometry(curve, 16, r, 5, false), material);
  };

  const shoulder = (x) => width * interpolate([[rear, 0.87], [rear + 0.28, 0.99], [axles[1], 1.025],
    [-0.1, 0.98], [axles[0], 1.035], [front - 0.32, 0.99], [front, 0.79]], x);
  const deck = (x) => belt + interpolate([[rear, -0.15], [rear + 0.32, -0.015], [0, 0.025],
    [cabin[3], 0.025], [front - 0.38, -0.075], [front, -0.20]], x);
  const sill = (x) => {
    const arch = radius + 0.055;
    return Math.max(clearance, ...axles.map((axle) =>
      Math.abs(x - axle) < arch ? radius + Math.sqrt(arch * arch - (x - axle) ** 2) : clearance));
  };
  const crossSection = [
    // [altura normalizada, anchura normalizada] desde el centro del capó hasta el faldón.
    [1, 0], [0.995, 0.36], [0.975, 0.64], [0.935, 0.82], [0.86, 0.95], [0.73, 1],
    [0.45, 1], [0.21, 0.98], [0.055, 0.93], [0, 0.86],
  ];
  function hullPoint(x, t) {
    const f = Math.abs(t * 2 - 1) * (crossSection.length - 1);
    const index = Math.min(crossSection.length - 2, Math.floor(f));
    const [y0, z0] = crossSection[index];
    const [y1, z1] = crossSection[index + 1];
    const factor = f - index;
    const w = THREE.MathUtils.lerp(z0, z1, factor);
    const outer = sill(x);
    // Los pasos de rueda recortan el lateral sin quitar volumen al guardabarros.
    const floor = THREE.MathUtils.lerp(clearance, outer, Math.min(1, w * 1.2));
    const top = deck(x) - w * w * 0.035;
    const y = THREE.MathUtils.lerp(floor, Math.max(floor + 0.026, top), THREE.MathUtils.lerp(y0, y1, factor));
    return [x, y, Math.sign(t - 0.5) * w * shoulder(x)];
  }
  add(surface(112, 36, (s, t) => hullPoint(THREE.MathUtils.lerp(rear, front, s), t)), [paint]);
  // Cierra las caras frontal y trasera debajo del capó y del portón.
  for (const x of [front, rear]) {
    add(surface(8, 36, (s, t) => {
      const [, y, z] = hullPoint(x, t);
      return [x - Math.sign(x) * 0.05 * s, THREE.MathUtils.lerp(clearance, y, s), z * (0.9 + s * 0.1)];
    }), [paint]);
  }

  const [rearGlass, roofBack, roofFront, frontGlass] = cabin;
  anchors.rear_window = [(rearGlass + roofBack) / 2, roof, 0];
  anchors.trunk = [(rear + rearGlass) / 2, belt, 0];
  const cabinTop = (x) => interpolate([[rearGlass, deck(rearGlass) + 0.015], [roofBack, roof - 0.045],
    [(roofFront + roofBack) / 2, roof], [roofFront, roof - 0.045], [frontGlass, deck(frontGlass) + 0.015]], x);
  add(surface(92, 44, (s, t) => {
    const x = THREE.MathUtils.lerp(rearGlass, frontGlass, s);
    const u = Math.abs(t * 2 - 1);
    const edge = deck(x) - 0.035;
    const y = THREE.MathUtils.lerp(edge, cabinTop(x), 1 - u ** 6);
    return [x, y, Math.sign(t - 0.5) * u * shoulder(x) * 0.92];
  }, (s, t) => {
    const x = THREE.MathUtils.lerp(rearGlass, frontGlass, s);
    const u = Math.abs(t * 2 - 1);
    const pillar = doors.slice(1).some((position) => Math.abs(position - x) < 0.036);
    if (s < 0.035 || s > 0.97 || u > 0.979 || (u > 0.7 && pillar)) return 2;
    if ((x < roofBack - 0.035 || x > roofFront + 0.035) && u < 0.91) return 1;
    return u > 0.70 ? 1 : 0;
  }), [paint, glass, trim]);

  const wheelProfile = [[0.02, -0.103], [radius * 0.72, -0.103], [radius * 0.91, -0.098], [radius * 0.985, -0.078],
    [radius, -0.045], [radius, 0.048], [radius * 0.974, 0.086], [radius * 0.86, 0.107], [radius * 0.69, 0.107]];
  for (const axle of axles) {
    for (const sign of [-1, 1]) {
      const z = sign * (shoulder(axle) - 0.055);
      add(new THREE.LatheGeometry(wheelProfile.map(([x, y]) => new THREE.Vector2(x, y)), 48), tyre, axle, radius, z).rotation.x = sign * Math.PI / 2;
      const disk = (diameter, depth, material, offset) => {
        const wheel = add(new THREE.CylinderGeometry(diameter, diameter, depth, 36), material, axle, radius, z + sign * offset);
        wheel.rotation.x = Math.PI / 2;
      };
      disk(radius * 0.73, 0.06, alloy, 0.088);
      disk(radius * 0.63, 0.055, trim, 0.103);
      for (let i = 0; i < 10; i++) {
        const a = i * Math.PI / 5;
        const spoke = box([0.03, radius * 0.50, 0.025], alloy,
          [axle + Math.sin(a) * radius * 0.41, radius + Math.cos(a) * radius * 0.41, z + sign * 0.135], 0.01);
        spoke.rotation.z = -a + 0.13;
      }
      disk(radius * 0.19, 0.034, alloy, 0.143);
    }
  }
  for (const sign of [-1, 1]) {
    const out = (x) => sign * (shoulder(x) + 0.006);
    for (const x of doors) {
      line([[x, deck(x) - 0.10, out(x) * 0.95], [x - 0.018, belt - 0.26, out(x)],
        [x + 0.025, Math.max(clearance + 0.047, sill(x) + 0.018), out(x) * 0.94]], trim, 0.006);
    }
    for (const x of doors.slice(0, 2)) box([0.18, 0.023, 0.032], trim, [x - 0.22, belt - 0.14, out(x - 0.22)], 0.011);
    const x = cabin[3] - 0.22;
    const side = sign < 0 ? 'left' : 'right';
    box([0.17, 0.08, 0.19], trim, [x, belt + 0.015, out(x)], 0.03);
    box([0.25, 0.115, 0.22], paint, [x - 0.025, belt + 0.065, out(x) + sign * 0.092], 0.052);
    box([0.016, 0.073, 0.16], glass, [x - 0.15, belt + 0.065, out(x) + sign * 0.092], 0.017);

    anchors[side + '_mirror'] = [x - 0.025, belt + 0.065, out(x) + sign * 0.092];
    const lampCenter = [front - 0.045, belt - 0.175, sign * width * 0.70];
    anchors['headlight_' + side] = lampCenter;
    line([[front + 0.008, belt - 0.218, sign * width * 0.34], lampCenter,
      [front - 0.26, belt - 0.145, sign * width * 0.89]], headlamp, 0.024);
    line([[rear - 0.006, belt - 0.16, sign * width * 0.24], [rear + 0.043, belt - 0.14, sign * width * 0.61],
      [rear + 0.19, belt - 0.104, sign * width * 0.88]], taillight, 0.028);
  }
  box([0.042, 0.18, width * 1.17], trim, [front + 0.005, clearance + 0.22, 0], 0.065);
  for (const dy of [-0.045, 0, 0.045]) box([0.045, 0.01, width * 0.99], alloy,
    [front + 0.03, clearance + 0.22 + dy, 0], 0.005);
  box([0.025, 0.083, 0.39], plate, [front + 0.038, clearance + 0.097, 0], 0.014);
  box([0.025, 0.088, 0.41], plate, [rear - 0.015, belt - 0.38, 0], 0.014);
  box([0.05, 0.075, width * 1.35], trim, [rear + 0.025, clearance + 0.095, 0], 0.036);
  return car;
}
