// Coche visto desde arriba (el frontal arriba), en el estilo de iconos de rodi.es: dos tonos y trazo grueso.
// active: un código de rueda ('di') o una lista, que se pintan en amarillo; steer: grados de giro de las delanteras.
const wheels = { di: [20, 64], dd: [120, 64], ti: [20, 178], td: [120, 178] };
const FRONT = ['di', 'dd'];

const turn = (code, steer) => {
  const [x, y] = wheels[code];
  return FRONT.includes(code) && steer ? `rotate(${steer} ${x} ${y})` : undefined;
};

export default function CarMap({ active = [], steer = 0, arrows = false, className = 'carmap' }) {
  const highlighted = [].concat(active);
  return (
    <svg className={className} viewBox="-8 -6 156 252" aria-hidden="true">
      <defs>
        <marker id="car-arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="4" markerHeight="4" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 Z" className="arrow-head" />
        </marker>
      </defs>
      {highlighted.map((code) => {
        const [x, y] = wheels[code];
        return <rect key={'halo-' + code} x={x - 15} y={y - 25} width="30" height="50" rx="12" className="tyre-halo" transform={turn(code, steer)} />;
      })}
      {Object.entries(wheels).map(([code, [x, y]]) => (
        <rect key={code} x={x - 9} y={y - 19} width="18" height="38" rx="6" transform={turn(code, steer)}
          className={highlighted.includes(code) ? 'tyre active' : 'tyre'} />
      ))}
      <path className="body" d="M70 10 C102 10 110 22 111 50 L112 192 C112 218 100 230 70 230 C40 230 28 218 28 192 L29 50 C30 22 38 10 70 10 Z" />
      <path className="body" d="M29 86 L18 82 Q14 88 18 94 L29 96 M111 86 L122 82 Q126 88 122 94 L111 96" />
      <path className="glass" d="M44 76 Q70 64 96 76 L91 102 Q70 96 49 102 Z" />
      <path className="glass" d="M49 170 Q70 176 91 170 L94 190 Q70 198 46 190 Z" />
      <path className="detail" d="M52 112 L52 158 M88 112 L88 158 M46 24 Q52 18 60 18 M94 24 Q88 18 80 18" />
      {arrows && (
        <>
          <path className="steer-arrow" d="M38 30 Q24 18 6 30" markerEnd="url(#car-arrow)" />
          <path className="steer-arrow" d="M140 30 Q126 18 108 30" markerEnd="url(#car-arrow)" />
        </>
      )}
    </svg>
  );
}
