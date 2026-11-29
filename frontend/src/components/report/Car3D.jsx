import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { useT } from '../../i18n';
import { buildReportCar } from './carGeometry';
import { anchorFor, damageLevel, hasAnchor, LEVEL_COLORS } from './damage';

// Coche genérico (sin marca) visto en 3D, con un punto por daño en su pieza. Se gira con el dedo; al tocar un
// punto se elige ese daño. Las posiciones de cada pieza están en damage.js.
const TARGET = new THREE.Vector3(0, 0.7, 0);

const VIEWS = {
  overview: [4.6, 2.6, -5.5],
  front: [7.2, 2.3, -0.01],
  rear: [-7.2, 2.3, -0.01],
};

// Sombra suave: un degradado radial dibujado en un canvas.
function softShadow() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const context = canvas.getContext('2d');
  const gradient = context.createRadialGradient(64, 64, 8, 64, 64, 64);
  gradient.addColorStop(0, 'rgba(0,0,0,0.85)');
  gradient.addColorStop(0.45, 'rgba(0,0,0,0.52)');
  gradient.addColorStop(1, 'rgba(0,0,0,0)');
  context.fillStyle = gradient;
  context.fillRect(0, 0, 128, 128);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(canvas), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2;
  return shadow;
}

// Punto de un daño encima de la carrocería: se lanza un rayo desde fuera hacia la pieza (desde delante o detrás
// para parachoques y luces, desde arriba para techo, capó, maletero y lunas, y de lado para el resto) y se queda
// justo por fuera del primer impacto. Sirve para las tres carrocerías sin medir cada una.
const FROM_FRONT = /^(front_bumper|headlight)/;
const FROM_REAR = /^(rear_bumper|taillight)/;
const FROM_TOP = /^(hood|roof|trunk|windshield|rear_window)$/;
const surfaceRay = new THREE.Raycaster();
function surfacePoint(car, part, body) {
  const [x, y, z] = car.userData.anchors[part] ?? anchorFor(part, body);
  const start = FROM_FRONT.test(part) ? [6, y, z] : FROM_REAR.test(part) ? [-6, y, z] : FROM_TOP.test(part) ? [x, 6, z] : [x, y, Math.sign(z) * 6];
  const origin = new THREE.Vector3(...start);
  surfaceRay.set(origin, new THREE.Vector3(x, y, z).sub(origin).normalize());
  car.updateMatrixWorld(true); // se llama antes del primer dibujado
  const [hit] = surfaceRay.intersectObject(car, true);
  if (!hit) return [x, y, z];
  const point = hit.point.add(surfaceRay.ray.direction.clone().multiplyScalar(-0.07));
  return [point.x, point.y, point.z];
}

// children: el bocadillo de cómic del daño elegido; se dibuja encima del coche apuntando a su punto.
export default function Car3D({ damages, selected, onSelect, label, body = 'hatchback', color, children }) {
  const { t } = useT();
  const [unavailable, setUnavailable] = useState(false);
  const [activeView, setActiveView] = useState('overview');
  const holder = useRef(null);
  const bubble = useRef(null);
  const scene = useRef({});

  // Montaje: escena, cámara, controles y bucle de dibujo; se limpia todo al salir.
  useEffect(() => {
    const element = holder.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setUnavailable(true);
      return;
    }
    setUnavailable(false);
    setActiveView('overview');
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.14;
    element.appendChild(renderer.domElement);
    const world = new THREE.Scene();
    // Reflejos de estudio en la pintura y los cristales.
    const studio = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    const environment = studio.fromScene(room, 0.04);
    world.environment = environment.texture;
    room.dispose();
    studio.dispose();
    world.add(new THREE.HemisphereLight(0xeaf2ff, 0x424957, 1.4));
    const key = new THREE.DirectionalLight(0xe7f0ff, 2);
    key.position.set(4, 7, -4);
    const rim = new THREE.DirectionalLight(0xffffff, 1.1);
    rim.position.set(-4, 5, 3);
    const car = buildReportCar(body, color);
    const shadow = softShadow();
    shadow.scale.set(6.1, 3.1, 1);
    shadow.position.y = -0.008;
    world.add(key, rim, car, shadow);
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100);
    camera.position.set(...VIEWS.overview);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(TARGET);
    Object.assign(controls, { enablePan: false, enableDamping: !reducedMotion, minDistance: 3.8, maxDistance: 11,
      minPolarAngle: 0.44, maxPolarAngle: Math.PI / 2.04, rotateSpeed: 0.68 });
    controls.addEventListener('start', () => {
      scene.current.focus = null;
      setActiveView(null);
    });

    const markers = new THREE.Group();
    world.add(markers);
    const resize = () => {
      const width = element.clientWidth;
      const height = element.clientHeight;
      if (!width || !height) return;
      renderer.setSize(width, height);
      camera.aspect = width / height;
      camera.fov = camera.aspect < 1.32 ? 39 : 34;
      camera.updateProjectionMatrix();
      scene.current.dirty = true;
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

    const angle = new THREE.Spherical();
    const endAngle = new THREE.Spherical();
    const offset = new THREE.Vector3();
    renderer.setAnimationLoop(() => {
      const state = scene.current;
      const moving = Boolean(state.focus);
      if (moving) {
        if (reducedMotion || camera.position.distanceToSquared(state.focus) < 0.0004) {
          camera.position.copy(state.focus);
          state.focus = null;
        } else {
          angle.setFromVector3(offset.copy(camera.position).sub(TARGET));
          endAngle.setFromVector3(offset.copy(state.focus).sub(TARGET));
          const turn = endAngle.theta - angle.theta;
          angle.theta += Math.atan2(Math.sin(turn), Math.cos(turn)) * 0.13;
          angle.phi = THREE.MathUtils.lerp(angle.phi, endAngle.phi, 0.13);
          angle.radius = THREE.MathUtils.lerp(angle.radius, endAngle.radius, 0.13);
          camera.position.setFromSpherical(angle).add(TARGET);
        }
      }
      const controlsMoved = controls.update();
      if (!moving && !controlsMoved && !state.dirty) return;
      for (const marker of markers.children) {
        const ring = marker.children[1];
        ring.scale.setScalar(marker.userData.active ? 1.36 : 1);
        ring.material.opacity = marker.userData.active ? 0.84 : 0.38;
        ring.lookAt(camera.position);
      }
      renderer.render(world, camera);
      placeBubble();
      state.dirty = false;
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
    Object.assign(scene.current, { markers, camera, car, focus: null, dirty: true }); // sin pisar onSelect, que se asigna en cada render

    return () => {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      controls.dispose();
      const materials = new Set();
      world.traverse((object) => {
        object.geometry?.dispose();
        for (const material of [object.material].flat()) if (material) materials.add(material);
      });
      for (const material of materials) {
        material.map?.dispose();
        material.dispose();
      }
      environment.dispose();
      Object.assign(scene.current, { markers: null, camera: null, car: null });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [body, color]);

  scene.current.onSelect = onSelect;

  // Puntos de los daños: uno por daño; si varios caen en la misma pieza, se separan un poco.
  useEffect(() => {
    const { markers } = scene.current;
    if (!markers) return;
    markers.children.forEach((marker) => marker.traverse((object) => { object.geometry?.dispose(); object.material?.dispose(); }));
    markers.clear();
    const used = {};
    for (const damage of damages.filter(hasAnchor)) {
      const count = (used[damage.part] = (used[damage.part] ?? 0) + 1) - 1;
      const [x, y, z] = surfacePoint(scene.current.car, damage.part, body);
      const color = LEVEL_COLORS[damageLevel(damage)];
      const marker = new THREE.Group();
      marker.add(new THREE.Mesh(new THREE.SphereGeometry(0.067, 16, 16), new THREE.MeshBasicMaterial({ color })));
      marker.add(new THREE.Mesh(new THREE.RingGeometry(0.106, 0.119, 28),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.7, side: THREE.DoubleSide })));
      marker.position.set(x + count * 0.16, y + count * 0.1, z);
      marker.userData.id = damage.id;
      markers.add(marker);
    }
    scene.current.dirty = true;
  }, [damages, body, color]);

  // Daño elegido: su punto late más y la cámara se pone de cara a él.
  useEffect(() => {
    const { markers } = scene.current;
    if (!markers) return;
    scene.current.dirty = true;
    for (const marker of markers.children) marker.userData.active = marker.userData.id === selected;
    const marker = markers.children.find((item) => item.userData.active);
    if (!marker) return;
    const { x, z } = marker.position;
    const direction = new THREE.Vector3(x, 0, z).normalize();
    if (!direction.lengthSq()) direction.set(1, 0, 0); // techo: desde delante
    scene.current.focus = TARGET.clone().add(direction.multiplyScalar(6.5)).setY(3);
    setActiveView(null);
  }, [selected, damages, body, color]);

  function chooseView(view) {
    onSelect(null);
    scene.current.focus = new THREE.Vector3(...VIEWS[view]);
    setActiveView(view);
  }

  return (
    <div className="car3d-wrap">
      <div ref={holder} className="car3d" role="img" aria-label={label} hidden={unavailable} />
      {unavailable ? (
        <p className="hint">{t('car3d_unavailable')}</p>
      ) : (
        <div className="car3d-views" role="group" aria-label={t('car3d_views')}>
          {Object.keys(VIEWS).map((view) => (
            <button key={view} type="button" aria-pressed={activeView === view} onClick={() => chooseView(view)}>
              {t('car3d_view_' + view)}
            </button>
          ))}
        </div>
      )}
      {children && <div ref={bubble} className={unavailable ? 'comic-bubble car3d-static-bubble' : 'comic-bubble'}
        role="dialog" aria-live="polite">{children}</div>}
    </div>
  );
}
