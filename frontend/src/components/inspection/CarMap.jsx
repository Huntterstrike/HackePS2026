import { useT } from '../../i18n';

// Coche visto desde arriba (el frontal arriba), en el estilo de iconos de rodi.es: dos tonos y trazo grueso.
// active: un código de rueda ('di') o una lista, que se pintan en amarillo; steer: grados de giro de las delanteras.
// progress: { di: 'done' | 'current' | 'pending', … } para el avance de la inspección; onSelect(code) hace las ruedas pulsables.
// status: { di: 'ok' | 'plan' | 'replace' | 'illegal' | 'unknown', … } pinta cada rueda con su semáforo.
// La carrocería se dibuja encima y tapa la mitad interior de cada rueda, como el guardabarros.
const wheels = { di: [24, 66], dd: [116, 66], ti: [24, 178], td: [116, 178] };
const FRONT = ['di', 'dd'];
const TYRE_CLASS = { done: 'tyre done', current: 'tyre active', pending: 'tyre' };

const turn = (code, steer) => {
  const [x, y] = wheels[code];
  return FRONT.includes(code) && steer ? `rotate(${steer} ${x} ${y})` : undefined;
};

export default function CarMap({ active = [], steer = 0, arrows = false, progress, status, onSelect, className = 'carmap' }) {
  const { t } = useT();
  const highlighted = [].concat(active);
  const tyreClass = (code) => (status ? 'tyre ' + status[code]
    : progress ? TYRE_CLASS[progress[code]] : highlighted.includes(code) ? 'tyre active' : 'tyre');
  return (
    <svg className={className} viewBox="-8 -6 156 252" aria-hidden={onSelect ? undefined : true}>
      <defs>
        <marker id="car-arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 Z" className="arrow-head" />
        </marker>
      </defs>
      {Object.entries(wheels).map(([code, [x, y]]) => (
        <rect key={code} x={x - 9} y={y - 19} width="18" height="38" rx="5" transform={turn(code, steer)} className={tyreClass(code)} />
      ))}
      <path className="body" d="M70 10 C102 10 110 22 111 50 L112 192 C112 218 100 230 70 230 C40 230 28 218 28 192 L29 50 C30 22 38 10 70 10 Z" />
      {/* Retrovisores, a la altura del final del parabrisas para no tocar las ruedas */}
      <path className="body" d="M29 100 L19 97 Q15 103 19 109 L29 110 M111 100 L121 97 Q125 103 121 109 L111 110" />
      <path className="glass" d="M44 76 Q70 64 96 76 L91 102 Q70 96 49 102 Z" />
      <path className="glass" d="M49 170 Q70 176 91 170 L94 190 Q70 198 46 190 Z" />
      <path className="detail" d="M52 112 L52 158 M88 112 L88 158 M46 24 Q52 18 60 18 M94 24 Q88 18 80 18" />
      {/* ✓ junto a las ruedas ya fotografiadas, por fuera del coche para que se vea */}
      {progress && Object.entries(wheels).filter(([code]) => progress[code] === 'done').map(([code, [x, y]]) => {
        const cx = x < 70 ? x - 12 : x + 12;
        return (
          <g key={'ok-' + code} className="tyre-check">
            <circle cx={cx} cy={y} r="10" />
            <path d={`M${cx - 5} ${y} l3.5 3.5 l6.5 -7`} />
          </g>
        );
      })}
      {/* Zonas pulsables encima de todo: saltar a esa rueda */}
      {onSelect && Object.entries(wheels).map(([code, [x, y]]) => (
        <rect key={'hit-' + code} x={x - 22} y={y - 30} width="44" height="60" rx="10" className="tyre-hit"
          role="button" tabIndex={0} aria-label={t('go_to_wheel', { wheel: t(code) })}
          aria-current={progress?.[code] === 'current' ? 'step' : undefined}
          onClick={() => onSelect(code)}
          onKeyDown={(event) => (event.key === 'Enter' || event.key === ' ') && (event.preventDefault(), onSelect(code))} />
      ))}
      {arrows && (
        <>
          <path className="steer-arrow" d="M38 30 Q24 18 6 30" markerEnd="url(#car-arrow)" />
          <path className="steer-arrow" d="M140 30 Q126 18 108 30" markerEnd="url(#car-arrow)" />
        </>
      )}
    </svg>
  );
}
