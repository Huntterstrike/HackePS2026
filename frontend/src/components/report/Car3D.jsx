import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { ANCHORS, damageLevel, hasAnchor, LEVEL_COLORS } from './damage';

// Coche genérico (sin marca) visto en 3D, con un punto por daño en su pieza. Se gira con el dedo; al tocar un
// punto se elige ese daño. Las posiciones de cada pieza están en damage.js.
const TARGET = new THREE.Vector3(0, 0.7, 0);

// Perfil lateral (x, y) extruido a lo ancho: carrocería y, un poco más ancha, la zona de cristales.
// path: [x, y] es una recta; [cx, cy, x, y], una curva con punto de control.
function extrude(path, depth, material) {
  const shape = new THREE.Shape();
  shape.moveTo(...path[0]);
  for (const step of path.slice(1)) {
    if (step.length === 2) shape.lineTo(...step);
    else shape.quadraticCurveTo(...step);
  }
  const geometry = new THREE.ExtrudeGeometry(shape, { depth, curveSegments: 24, bevelEnabled: true, bevelSize: 0.08,
    bevelThickness: 0.08, bevelSegments: 6 });
  geometry.translate(0, 0, -depth / 2);
  return new THREE.Mesh(geometry, material);
}

function buildCar() {
  const car = new THREE.Group();
  const paint = new THREE.MeshPhysicalMaterial({ color: 0xd7dbe1, metalness: 0.25, roughness: 0.35, clearcoat: 1, clearcoatRoughness: 0.08 });
  const glass = new THREE.MeshPhysicalMaterial({ color: 0x1b2530, metalness: 0.2, roughness: 0.05, clearcoat: 1 });
  const rubber = new THREE.MeshStandardMaterial({ color: 0x1d1e20, roughness: 0.9 });
  const rim = new THREE.MeshStandardMaterial({ color: 0xa9adb5, metalness: 0.8, roughness: 0.3 });
  car.add(extrude([[-2.08, 0.32], [2.0, 0.32], [2.18, 0.34, 2.17, 0.58], [2.15, 0.84, 1.95, 0.88], [1.1, 0.99],
    [0.85, 1.05, 0.55, 1.4], [-0.2, 1.5, -0.95, 1.44], [-1.35, 1.3, -1.62, 1.07], [-2.0, 1.0],
    [-2.18, 0.98, -2.18, 0.7], [-2.16, 0.5], [-2.15, 0.32, -2.08, 0.32]], 1.6, paint));
  car.add(extrude([[1.02, 1.0], [0.8, 1.08, 0.58, 1.36], [-0.2, 1.44, -0.9, 1.39], [-1.25, 1.27, -1.52, 1.07]], 1.64, glass));
  for (const [x, z] of [[1.3, -0.84], [1.3, 0.84], [-1.3, -0.84], [-1.3, 0.84]]) {
    const tyre = new THREE.Mesh(new THREE.CylinderGeometry(0.36, 0.36, 0.26, 32), rubber);
    const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.27, 24), rim);
    for (const part of [tyre, hub]) { part.rotation.x = Math.PI / 2; part.position.set(x, 0.36, z); car.add(part); }
  }
  const lamp = (color, x, y, z) => {
    const light = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.12, 0.38),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.6 }));
    light.position.set(x, y, z);
    car.add(light);
  };
  for (const z of [-0.55, 0.55]) { lamp(0xfff4c2, 2.11, 0.74, z); lamp(0xd62828, -2.15, 0.84, z); }
  for (const z of [-0.95, 0.95]) {
    const mirror = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.12, 0.14), paint);
    mirror.position.set(0.72, 1.06, z);
    car.add(mirror);
  }
  const shadow = new THREE.Mesh(new THREE.CircleGeometry(1, 48),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.18 }));
  shadow.rotation.x = -Math.PI / 2;
  shadow.scale.set(2.6, 1.25, 1);
  shadow.position.y = 0.001;
  car.add(shadow);
  return car;
}

export default function Car3D({ damages, selected, onSelect, label }) {
  const holder = useRef(null);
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
    world.add(sun, buildCar());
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

    // Un toque (no un arrastre) sobre un punto elige su daño.
    const pointer = new THREE.Vector2();
    const ray = new THREE.Raycaster();
    let down = null;
    const onDown = (event) => { down = [event.clientX, event.clientY]; };
    const onUp = (event) => {
      if (!down || Math.hypot(event.clientX - down[0], event.clientY - down[1]) > 6) return;
      const box = renderer.domElement.getBoundingClientRect();
      pointer.set(((event.clientX - box.left) / box.width) * 2 - 1, -((event.clientY - box.top) / box.height) * 2 + 1);
      ray.setFromCamera(pointer, camera);
      const hit = ray.intersectObjects(markers.children, true)[0];
      if (hit) scene.current.onSelect?.(hit.object.userData.id ?? hit.object.parent.userData.id);
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);

    const clock = new THREE.Clock();
    renderer.setAnimationLoop(() => {
      const time = clock.getElapsedTime();
      for (const marker of markers.children) {
        const pulse = 1 + 0.35 * Math.sin(time * 4);
        marker.children[1].scale.setScalar(marker.userData.active ? pulse * 1.4 : pulse);
        marker.children[1].lookAt(camera.position);
      }
      // Al elegir un daño desde la lista, la cámara gira hasta ponerlo de frente.
      if (scene.current.focus) camera.position.lerp(scene.current.focus, 0.08);
      controls.update();
      renderer.render(world, camera);
    });
    scene.current = { markers, controls, camera };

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
      const [x, y, z] = ANCHORS[damage.part];
      const color = LEVEL_COLORS[damageLevel(damage)];
      const marker = new THREE.Group();
      marker.add(new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 20), new THREE.MeshBasicMaterial({ color })));
      marker.add(new THREE.Mesh(new THREE.RingGeometry(0.16, 0.21, 32),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.7, side: THREE.DoubleSide })));
      marker.position.set(x + count * 0.16, y + count * 0.1, z);
      marker.userData.id = damage.id;
      markers.add(marker);
    }
  }, [damages]);

  // Daño elegido: su punto late más y la cámara se pone de cara a él.
  useEffect(() => {
    const { markers, controls } = scene.current;
    for (const marker of markers.children) marker.userData.active = marker.userData.id === selected;
    const damage = damages.find((item) => item.id === selected);
    if (!damage || !hasAnchor(damage)) return;
    const [x, , z] = ANCHORS[damage.part];
    const direction = new THREE.Vector3(x, 0, z).normalize();
    if (!direction.lengthSq()) direction.set(1, 0, 0); // techo: desde delante
    scene.current.focus = TARGET.clone().add(direction.multiplyScalar(6.5)).setY(3);
    controls.autoRotate = false;
  }, [selected, damages]);

  return <div ref={holder} className="car3d" role="img" aria-label={label} />;
}
