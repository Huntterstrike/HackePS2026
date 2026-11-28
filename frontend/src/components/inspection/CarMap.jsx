// Coche visto desde arriba (el frontal arriba). Resalta las ruedas de `active` y puede girar las delanteras.
// active: un código de rueda ('di') o una lista; steer: grados de giro de las ruedas delanteras.
const wheels = { di: [26, 62], dd: [114, 62], ti: [26, 180], td: [114, 180] };
const FRONT = ['di', 'dd'];

function Tyre({ code, steer }) {
  const [x, y] = wheels[code];
  const turn = FRONT.includes(code) && steer ? `rotate(${steer} ${x} ${y})` : undefined;
  return (
    <g transform={turn}>
      <rect x={x - 8} y={y - 18} width="16" height="36" rx="5" className="tyre" />
      {[-10, -3.5, 3, 9.5].map((dy) => <rect key={dy} x={x - 5} y={y + dy - 1} width="10" height="2" rx="1" className="tread" />)}
    </g>
  );
}

function Highlight({ code, steer }) {
  const [x, y] = wheels[code];
  const turn = FRONT.includes(code) && steer ? `rotate(${steer} ${x} ${y})` : undefined;
  return <rect x={x - 13} y={y - 23} width="26" height="46" rx="9" className="tyre-ring" transform={turn} />;
}

export default function CarMap({ active = [], steer = 0, arrows = false, className = 'carmap', label }) {
  const highlighted = [].concat(active);
  return (
    <svg className={className} viewBox="-6 0 152 240" role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <defs>
        <marker id="car-arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 Z" className="arrow-head" />
        </marker>
      </defs>
      {Object.keys(wheels).map((code) => <Tyre key={code} code={code} steer={steer} />)}
      {/* Carrocería */}
      <path className="body" d="M70 12 C100 12 108 22 110 48 L112 190 C112 214 100 228 70 228 C40 228 28 214 28 190 L30 48 C32 22 40 12 70 12 Z" />
      <path className="crease" d="M56 26 L53 62 M84 26 L87 62" />
      <ellipse className="mirror" cx="25" cy="86" rx="6" ry="4" />
      <ellipse className="mirror" cx="115" cy="86" rx="6" ry="4" />
      <path className="glass" d="M44 72 Q70 61 96 72 L92 98 Q70 91 48 98 Z" />
      <rect className="roof" x="46" y="102" width="48" height="60" rx="10" />
      <path className="glass" d="M48 166 Q70 172 92 166 L95 186 Q70 195 45 186 Z" />
      <ellipse className="headlight" cx="46" cy="22" rx="9" ry="4" transform="rotate(-22 46 22)" />
      <ellipse className="headlight" cx="94" cy="22" rx="9" ry="4" transform="rotate(22 94 22)" />
      <rect className="taillight" x="38" y="219" width="17" height="5" rx="2" />
      <rect className="taillight" x="85" y="219" width="17" height="5" rx="2" />
      {highlighted.map((code) => <Highlight key={code} code={code} steer={steer} />)}
      {arrows && (
        <>
          <path className="steer-arrow" d="M36 34 Q24 22 8 32" markerEnd="url(#car-arrow)" />
          <path className="steer-arrow" d="M138 34 Q126 22 110 32" markerEnd="url(#car-arrow)" />
        </>
      )}
    </svg>
  );
}
