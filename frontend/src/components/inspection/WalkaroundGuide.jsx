import { useT } from '../../i18n';
import CarMap from './CarMap';

// Vuelta de 360° vista desde arriba (el morro arriba): empieza delante del coche y lo rodea por su izquierda
// (antihorario visto desde arriba), que es el protocolo con el que el análisis sabe de qué lado es cada daño.
const PATH = 'M100 22 A80 102 0 1 0 100 226 A80 102 0 1 0 100 22'; // sweep 0: antihorario en pantalla
// Flechas en el sentido de la marcha: por la izquierda se baja, por abajo hacia la derecha, por la derecha se sube.
const ARROWS = [[37, 70, 110], [37, 178, 70], [100, 226, 0], [163, 178, -70], [163, 70, -110]]; // x, y, giro

export default function WalkaroundGuide() {
  const { t } = useT();
  return (
    <figure className="walkaround" aria-label={t('walk_label')}>
      <figcaption>↓ {t('walk_start')}</figcaption>
      <div className="walkaround-stage">
        <CarMap className="carmap walkaround-car" />
        <svg className="walkaround-path" viewBox="0 0 200 248" aria-hidden="true">
          <path d={PATH} className="walk-line" />
          {ARROWS.map(([x, y, angle]) => (
            <path key={x + '-' + y} d="M-5 -6 L4 0 L-5 6" className="walk-arrow" transform={`translate(${x} ${y}) rotate(${angle})`} />
          ))}
          <g className="walk-start"><circle cx="100" cy="22" r="6" /></g>
          {/* El móvil que graba, dando la vuelta (animación CSS a lo largo del recorrido; quieto si se reducen animaciones) */}
          <g className="walker" style={{ offsetPath: `path('${PATH}')` }}>
            <rect x="-7" y="-11" width="14" height="22" rx="3" />
            <circle cx="0" cy="-5" r="2.6" className="walker-lens" />
          </g>
        </svg>
      </div>
    </figure>
  );
}
