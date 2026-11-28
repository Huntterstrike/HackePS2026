import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { anchorFor, damageLevel, hasAnchor, LEVEL_COLORS } from './damage';

// Coche genérico (sin marca) visto en 3D, con un punto por daño en su pieza. Se gira con el dedo; al tocar un
// punto se elige ese daño. Las posiciones de cada pieza están en damage.js.
const TARGET = new THREE.Vector3(0, 0.7, 0);

// Tres carrocerías con la misma estructura. upper: contorno de arriba desde el morro hasta la zaga
// ([x, y] recta; [cx, cy, x, y] curva con punto de control); glass: zona de cristales; doors: x de las juntas.
const BODIES = {
  hatchback: {
    front: 1.9, rear: -1.66, base: 0.3, wheel: 0.33, axles: [1.18, -1.08], width: 1.56, belt: 0.99, doors: [0.84, -0.24, -1.08],
    upper: [[2.0, 0.32, 1.99, 0.56], [1.97, 0.82, 1.77, 0.88], [0.98, 0.98], [0.73, 1.05, 0.43, 1.42], [-0.35, 1.5, -1.25, 1.42],
      [-1.6, 1.4, -1.68, 1.0], [-1.72, 0.62]],
    glass: [[0.9, 0.99], [0.68, 1.07, 0.45, 1.37], [-0.35, 1.44, -1.22, 1.37], [-1.62, 1.38, -1.74, 1.02]],
  },
  sedan: {
    front: 2.08, rear: -2.1, base: 0.32, wheel: 0.35, axles: [1.3, -1.3], width: 1.6, belt: 1.0, doors: [0.95, -0.1, -1.12],
    upper: [[2.18, 0.34, 2.17, 0.58], [2.15, 0.84, 1.95, 0.88], [1.1, 0.99], [0.85, 1.05, 0.55, 1.4], [-0.2, 1.5, -0.95, 1.44],
      [-1.35, 1.3, -1.62, 1.07], [-2.0, 1.0], [-2.18, 0.98, -2.18, 0.7]],
    glass: [[1.02, 1.0], [0.8, 1.08, 0.58, 1.36], [-0.2, 1.44, -0.9, 1.39], [-1.38, 1.33, -1.66, 1.08]],
  },
  suv: {
    front: 2.15, rear: -2.12, base: 0.42, wheel: 0.4, axles: [1.35, -1.35], width: 1.7, belt: 1.16, doors: [1.0, -0.1, -1.2],
    upper: [[2.25, 0.44, 2.24, 0.7], [2.22, 1.0, 2.02, 1.04], [1.15, 1.14], [0.9, 1.22, 0.62, 1.62], [-0.3, 1.72, -1.75, 1.66],
      [-2.05, 1.62, -2.1, 1.2], [-2.16, 0.75]],
    glass: [[1.07, 1.15], [0.85, 1.25, 0.65, 1.58], [-0.3, 1.66, -1.72, 1.61], [-2.1, 1.6, -2.16, 1.2]],
  },
};
// Color de la ficha del coche (códigos de vehicles.js); sin color, gris claro.
const PAINT = { white: 0xf2f3f5, black: 0x1c1d20, grey: 0x6b7078, silver: 0xc5cad1, blue: 0x2456a6, red: 0xb3202a,
  green: 0x2f6b45, yellow: 0xe8c21a, orange: 0xe0701c, brown: 0x6b4a32, beige: 0xd8c7a3 };

function shapeFrom(start, steps) {
  const shape = new THREE.Shape();
  shape.moveTo(...start);
  for (const step of steps) {
    if (step.length === 2) shape.lineTo(...step);
    else shape.quadraticCurveTo(...step);
  }
  return shape;
}

function extrude(shape, depth, material) {
  const geometry = new THREE.ExtrudeGeometry(shape, { depth, curveSegments: 24, bevelEnabled: true, bevelSize: 0.08,
    bevelThickness: 0.08, bevelSegments: 6 });
  geometry.translate(0, 0, -depth / 2);
  return new THREE.Mesh(geometry, material);
}

// Perfil lateral de la carrocería con los pasos de rueda recortados.
function bodyShape({ front, rear, base, wheel, axles: [frontAxle, rearAxle], upper }) {
  const arch = wheel + 0.07;
  const shape = new THREE.Shape();
  shape.moveTo(rear + 0.08, base);
  shape.lineTo(rearAxle - arch, base);
  shape.absarc(rearAxle, wheel, arch, Math.PI, 0, true);
  shape.lineTo(frontAxle - arch, base);
  shape.absarc(frontAxle, wheel, arch, Math.PI, 0, true);
  shape.lineTo(front - 0.08, base);
  for (const step of upper) {
    if (step.length === 2) shape.lineTo(...step);
    else shape.quadraticCurveTo(...step);
  }
  shape.lineTo(rear, base + 0.18);
  shape.quadraticCurveTo(rear, base, rear + 0.08, base);
  return shape;
}

// Sombra suave: un degradado radial dibujado en un canvas.
function softShadow() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const context = canvas.getContext('2d');
  const gradient = context.createRadialGradient(64, 64, 8, 64, 64, 64);
  gradient.addColorStop(0, 'rgba(0,0,0,0.45)');
  gradient.addColorStop(1, 'rgba(0,0,0,0)');
  context.fillStyle = gradient;
  context.fillRect(0, 0, 128, 128);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(canvas), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2;
  return shadow;
}

function buildCar(type, color) {
  const body = BODIES[type] ?? BODIES.hatchback;
  const { front, rear, base, wheel, axles, width, belt, doors } = body;
  const side = width / 2 + 0.081; // cara lateral de la carrocería (con el bisel)
  const car = new THREE.Group();
  const add = (geometry, material, x, y, z, setup) => {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    setup?.(mesh);
    car.add(mesh);
    return mesh;
  };
  const paint = new THREE.MeshPhysicalMaterial({ color: PAINT[color] ?? 0xd7dbe1, metalness: 0.3, roughness: 0.32,
    clearcoat: 1, clearcoatRoughness: 0.06 });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x1b2530, metalness: 0.2, roughness: 0.05, clearcoat: 1 });
  const trim = new THREE.MeshStandardMaterial({ color: 0x15171a, roughness: 0.6 });
  const rubber = new THREE.MeshStandardMaterial({ color: 0x1d1e20, roughness: 0.9 });
  const alloy = new THREE.MeshStandardMaterial({ color: 0xb9bdc4, metalness: 0.9, roughness: 0.25 });

  car.add(extrude(bodyShape(body), width, paint));
  car.add(extrude(shapeFrom(body.glass[0], body.glass.slice(1)), width + 0.04, glass));

  // Ruedas: neumático, llanta de cinco radios y tapacubos, a los dos lados.
  for (const x of axles) {
    for (const z of [-1, 1]) {
      const outer = z * (width / 2 + 0.04);
      // Neumático con el flanco redondeado (un toro) y la banda de rodadura dentro.
      add(new THREE.TorusGeometry(wheel - 0.1, 0.1, 16, 48), rubber, x, wheel, outer);
      add(new THREE.CylinderGeometry(wheel - 0.02, wheel - 0.02, 0.2, 40), rubber, x, wheel, outer, (m) => { m.rotation.x = Math.PI / 2; });
      add(new THREE.CylinderGeometry(wheel * 0.66, wheel * 0.66, 0.27, 32), trim, x, wheel, outer, (m) => { m.rotation.x = Math.PI / 2; });
      const face = outer + z * 0.14;
      for (let spoke = 0; spoke < 5; spoke++) {
        add(new THREE.BoxGeometry(0.07, wheel * 1.2, 0.03), alloy, x, wheel, face, (m) => { m.rotation.z = (spoke * 2 * Math.PI) / 5; });
      }
      add(new THREE.CylinderGeometry(wheel * 0.18, wheel * 0.18, 0.04, 20), alloy, x, wheel, face, (m) => { m.rotation.x = Math.PI / 2; });
    }
  }

  // Juntas de las puertas, tiradores y retrovisores.
  for (const z of [-side, side]) {
    for (const x of doors) add(new THREE.BoxGeometry(0.012, belt - base - 0.14, 0.006), trim, x, (belt + base) / 2 + 0.04, z);
    for (const x of doors.slice(0, -1)) add(new THREE.BoxGeometry(0.16, 0.035, 0.03), trim, x - 0.22, belt - 0.13, z);
    add(new THREE.BoxGeometry(0.22, 0.13, 0.16), paint, axles[0] - 0.55, belt + 0.06, z * 1.07);
    add(new THREE.BoxGeometry(0.01, 0.1, 0.13), glass, axles[0] - 0.665, belt + 0.06, z * 1.07);
  }

  // Morro y zaga: parrilla, faros, pilotos y matrículas.
  // Superficie del morro y de la zaga: el punto más saliente del perfil más el bisel de la extrusión.
  const xs = body.upper.flatMap((step) => step.filter((_, index) => index % 2 === 0));
  const nose = Math.max(...xs) + 0.04;
  const tail = Math.min(...xs) - 0.1;
  add(new THREE.BoxGeometry(0.05, 0.16, width * 0.5), trim, nose, base + 0.26, 0);
  add(new THREE.BoxGeometry(0.03, 0.11, 0.52), new THREE.MeshStandardMaterial({ color: 0xf4f4f4 }), nose + 0.02, base + 0.08, 0);
  add(new THREE.BoxGeometry(0.03, 0.11, 0.52), new THREE.MeshStandardMaterial({ color: 0xf4f4f4 }), tail - 0.03, belt - 0.32, 0);
  const lamp = (hex, x, y, z) => add(new THREE.BoxGeometry(0.06, 0.1, width * 0.24),
    new THREE.MeshStandardMaterial({ color: hex, emissive: hex, emissiveIntensity: 0.7 }), x, y, z);
  for (const z of [-1, 1]) {
    lamp(0xfff4c2, nose - 0.05, base + 0.42, z * width * 0.34);
    lamp(0xd62828, tail, belt - 0.1, z * width * 0.34);
  }

  // Detalles: pilares, embellecedor, limpiaparabrisas, parrilla, antinieblas, luz diurna, taloneras, antena y escape.
  const chrome = new THREE.MeshStandardMaterial({ color: 0xd9dde2, metalness: 1, roughness: 0.2 });
  const glassShape = shapeFrom(body.glass[0], body.glass.slice(1)).getPoints(24);
  const glassTop = (x) => Math.max(...glassShape.filter((point) => Math.abs(point.x - x) < 0.25).map((point) => point.y), belt);
  const glassSide = (width + 0.04) / 2 + 0.085;
  const [glassFront, glassFrontY] = body.glass[0];
  const glassRear = body.glass.at(-1).at(-2);
  for (const z of [-1, 1]) {
    const pillar = doors[1];
    add(new THREE.BoxGeometry(0.09, glassTop(pillar) - belt, 0.01), trim, pillar, (glassTop(pillar) + belt) / 2, z * glassSide);
    add(new THREE.BoxGeometry(glassFront - glassRear, 0.025, 0.01), chrome, (glassFront + glassRear) / 2, belt + 0.01, z * glassSide);
    add(new THREE.BoxGeometry(axles[0] - axles[1] - 2 * (wheel + 0.07), 0.07, 0.03), trim, (axles[0] + axles[1]) / 2, base + 0.03, z * (side + 0.01));
  }
  for (const z of [-0.32, 0.22]) {
    add(new THREE.BoxGeometry(0.025, 0.02, 0.6), trim, glassFront + 0.03, glassFrontY + 0.11, z, (m) => { m.rotation.y = 0.3; });
  }
  if (type !== 'sedan') { // portón trasero con limpiaparabrisas
    const [rx, ry] = body.glass.at(-1).slice(-2);
    add(new THREE.BoxGeometry(0.02, 0.02, 0.42), trim, rx - 0.14, ry + 0.12, 0, (m) => { m.rotation.y = 0.35; });
  }
  for (let slat = 0; slat < 3; slat++) add(new THREE.BoxGeometry(0.02, 0.018, width * 0.48), chrome, nose + 0.03, base + 0.21 + slat * 0.05, 0);
  add(new THREE.BoxGeometry(0.05, 0.1, width * 0.62), trim, nose - 0.01, base + 0.06, 0);
  for (const z of [-1, 1]) {
    add(new THREE.CylinderGeometry(0.045, 0.045, 0.03, 20), new THREE.MeshStandardMaterial({ color: 0xfff7d6, emissive: 0xfff7d6, emissiveIntensity: 0.4 }),
      nose, base + 0.08, z * width * 0.37, (m) => { m.rotation.z = Math.PI / 2; });
    add(new THREE.BoxGeometry(0.02, 0.022, width * 0.24), new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xffffff, emissiveIntensity: 1 }),
      nose - 0.03, base + 0.51, z * width * 0.34);
  }
  const roofRear = glassRear + 0.35;
  add(new THREE.ConeGeometry(0.05, 0.11, 4), trim, roofRear, glassTop(roofRear) + 0.12, 0, (m) => { m.scale.set(2.2, 1, 0.6); });
  add(new THREE.CylinderGeometry(0.04, 0.04, 0.14, 16), chrome, rear - 0.03, base + 0.05, -width * 0.3, (m) => { m.rotation.z = Math.PI / 2; });
  if (type === 'hatchback') add(new THREE.BoxGeometry(0.2, 0.035, width * 0.8), trim, glassRear - 0.02, glassTop(glassRear + 0.15) + 0.05, 0);
  if (type === 'suv') {
    for (const z of [-1, 1]) add(new THREE.BoxGeometry(2.0, 0.04, 0.05), chrome, -0.55, glassTop(-0.55) + 0.12, z * (width / 2 - 0.12));
  }

  const shadow = softShadow();
  shadow.scale.set((front - rear) * 1.25, width * 1.7, 1);
  shadow.position.set((front + rear) / 2, 0.002, 0);
  car.add(shadow);
  return car;
}

// Punto de un daño encima de la carrocería: se lanza un rayo desde fuera hacia la pieza (desde delante o detrás
// para parachoques y luces, desde arriba para techo, capó, maletero y lunas, y de lado para el resto) y se queda
// justo por fuera del primer impacto. Sirve para las tres carrocerías sin medir cada una.
const FROM_FRONT = /^(front_bumper|headlight)/;
const FROM_REAR = /^(rear_bumper|taillight)/;
const FROM_TOP = /^(hood|roof|trunk|windshield|rear_window)$/;
const surfaceRay = new THREE.Raycaster();
function surfacePoint(car, part, body) {
  const [x, y, z] = anchorFor(part, body);
  const start = FROM_FRONT.test(part) ? [6, y, z] : FROM_REAR.test(part) ? [-6, y, z] : FROM_TOP.test(part) ? [x, 6, z] : [x, y, Math.sign(z) * 6];
  const origin = new THREE.Vector3(...start);
  surfaceRay.set(origin, new THREE.Vector3(x, y, z).sub(origin).normalize());
  if (!car) return [x, y, z];
  car.updateMatrixWorld(true); // se llama antes del primer dibujado
  const hit = surfaceRay.intersectObject(car, true).find((item) => !item.object.material.map); // la sombra no cuenta
  if (!hit) return [x, y, z];
  const point = hit.point.add(surfaceRay.ray.direction.clone().multiplyScalar(-0.07));
  return [point.x, point.y, point.z];
}

// children: el bocadillo de cómic del daño elegido; se dibuja encima del coche apuntando a su punto.
export default function Car3D({ damages, selected, onSelect, label, body = 'hatchback', color, children }) {
  const holder = useRef(null);
  const bubble = useRef(null);
  const scene = useRef({});

  // Montaje: escena, cámara, controles y bucle de dibujo; se limpia todo al salir.
  useEffect(() => {
    const element = holder.current;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    element.appendChild(renderer.domElement);
    const world = new THREE.Scene();
    // Reflejos de estudio en la pintura y los cristales.
    const studio = new THREE.PMREMGenerator(renderer);
    world.environment = studio.fromScene(new RoomEnvironment(), 0.04).texture;
    studio.dispose();
    world.add(new THREE.HemisphereLight(0xffffff, 0x8a8f99, 0.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.2);
    sun.position.set(4, 6, -3);
    const car = buildCar(body, color);
    world.add(sun, car);
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100);
    camera.position.set(5.4, 2.7, -4.8); // tres cuartos delantero izquierdo
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(TARGET);
    Object.assign(controls, { enablePan: false, enableDamping: true, minDistance: 4.5, maxDistance: 11,
      maxPolarAngle: Math.PI / 2.05, autoRotate: !matchMedia('(prefers-reduced-motion: reduce)').matches, autoRotateSpeed: 1.2 });
    controls.addEventListener('start', () => { controls.autoRotate = false; scene.current.focus = null; });

    const markers = new THREE.Group();
    world.add(markers);
    const resize = () => {
      const width = element.clientWidth;
      const height = element.clientHeight;
      renderer.setSize(width, height);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    // Un toque (no un arrastre) elige el punto visible más cercano al dedo, a menos de TAP_RADIUS píxeles:
    // los puntos son pequeños para acertar justo encima. Los que tapa la carrocería no cuentan.
    const TAP_RADIUS = 45;
    const ray = new THREE.Raycaster();
    const spot = new THREE.Vector3();
    let down = null;
    const onDown = (event) => { down = [event.clientX, event.clientY]; };
    const onUp = (event) => {
      if (!down || Math.hypot(event.clientX - down[0], event.clientY - down[1]) > 8) return;
      const box = renderer.domElement.getBoundingClientRect();
      const tapX = event.clientX - box.left;
      const tapY = event.clientY - box.top;
      let best = null;
      let bestDistance = TAP_RADIUS;
      for (const marker of markers.children) {
        marker.getWorldPosition(spot);
        const far = spot.distanceTo(camera.position);
        ray.set(camera.position, spot.clone().sub(camera.position).normalize());
        const blocker = ray.intersectObject(car, true)[0];
        if (blocker && blocker.distance < far - 0.2) continue;
        spot.project(camera);
        const distance = Math.hypot(((spot.x + 1) / 2) * box.width - tapX, ((1 - spot.y) / 2) * box.height - tapY);
        if (distance < bestDistance) { best = marker; bestDistance = distance; }
      }
      // Tocar lejos de cualquier punto cierra el bocadillo.
      scene.current.onSelect?.(best ? best.userData.id : null);
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);

    renderer.setAnimationLoop((now) => {
      const time = now / 1000;
      for (const marker of markers.children) {
        const pulse = 1 + 0.35 * Math.sin(time * 4);
        marker.children[1].scale.setScalar(marker.userData.active ? pulse * 1.4 : pulse);
        marker.children[1].lookAt(camera.position);
      }
      // Al elegir un daño desde la lista, la cámara gira hasta ponerlo de frente.
      if (scene.current.focus) camera.position.lerp(scene.current.focus, 0.08);
      controls.update();
      renderer.render(world, camera);
      placeBubble();
    });

    // El bocadillo sigue al punto elegido: arriba si el punto está en la mitad baja y abajo si está en la alta,
    // sin salirse por los lados (la cola apunta siempre al punto).
    const point = new THREE.Vector3();
    function placeBubble() {
      const box = bubble.current;
      const marker = markers.children.find((item) => item.userData.active);
      if (!box || !marker) return;
      marker.getWorldPosition(point).project(camera);
      const width = element.clientWidth;
      const x = ((point.x + 1) / 2) * width;
      const y = ((1 - point.y) / 2) * element.clientHeight;
      const half = box.offsetWidth / 2;
      const left = Math.min(Math.max(x, half + 4), width - half - 4);
      const above = y > element.clientHeight * 0.45;
      box.style.left = left + 'px';
      box.style.top = y + 'px';
      box.style.setProperty('--tail', (x - left + half) + 'px');
      box.classList.toggle('below', !above);
    }
    Object.assign(scene.current, { markers, controls, camera, car }); // sin pisar onSelect, que se asigna en cada render

    return () => {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      controls.dispose();
      world.traverse((object) => { object.geometry?.dispose(); object.material?.dispose(); });
      world.environment.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  scene.current.onSelect = onSelect;

  // Puntos de los daños: uno por daño; si varios caen en la misma pieza, se separan un poco.
  useEffect(() => {
    const { markers } = scene.current;
    markers.children.forEach((marker) => marker.traverse((object) => { object.geometry?.dispose(); object.material?.dispose(); }));
    markers.clear();
    const used = {};
    for (const damage of damages.filter(hasAnchor)) {
      const count = (used[damage.part] = (used[damage.part] ?? 0) + 1) - 1;
      const [x, y, z] = surfacePoint(scene.current.car, damage.part, body);
      const color = LEVEL_COLORS[damageLevel(damage)];
      const marker = new THREE.Group();
      marker.add(new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 20), new THREE.MeshBasicMaterial({ color })));
      marker.add(new THREE.Mesh(new THREE.RingGeometry(0.16, 0.21, 32),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.7, side: THREE.DoubleSide })));
      marker.position.set(x + count * 0.16, y + count * 0.1, z);
      marker.userData.id = damage.id;
      markers.add(marker);
    }
  }, [damages, body]);

  // Daño elegido: su punto late más y la cámara se pone de cara a él.
  useEffect(() => {
    const { markers, controls } = scene.current;
    for (const marker of markers.children) marker.userData.active = marker.userData.id === selected;
    const damage = damages.find((item) => item.id === selected);
    if (!damage || !hasAnchor(damage)) return;
    const [x, , z] = anchorFor(damage.part, body);
    const direction = new THREE.Vector3(x, 0, z).normalize();
    if (!direction.lengthSq()) direction.set(1, 0, 0); // techo: desde delante
    scene.current.focus = TARGET.clone().add(direction.multiplyScalar(6.5)).setY(3);
    controls.autoRotate = false;
  }, [selected, damages]);

  return (
    <div className="car3d-wrap">
      <div ref={holder} className="car3d" role="img" aria-label={label} />
      {children && <div ref={bubble} className="comic-bubble" role="dialog" aria-live="polite">{children}</div>}
    </div>
  );
}
