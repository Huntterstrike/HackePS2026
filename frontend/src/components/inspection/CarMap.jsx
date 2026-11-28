// Vista cenital mínima para que el mecánico sepa qué rueda toca.
const spots = { di: [6, 14], dd: [50, 14], ti: [6, 70], td: [50, 70] };

export default function CarMap({ active }) {
  return (
    <svg className="carmap" viewBox="0 0 64 100" aria-hidden="true">
      <rect x="14" y="4" width="36" height="92" rx="14" className="car" />
      {Object.entries(spots).map(([code, [x, y]]) => (
        <rect key={code} x={x} y={y} width="8" height="16" rx="2"
          className={code === active ? 'wheel active' : 'wheel'} />
      ))}
    </svg>
  );
}
