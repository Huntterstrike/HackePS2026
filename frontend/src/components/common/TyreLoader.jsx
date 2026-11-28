// Rueda de RODI girando mientras el backend trabaja. overlay = a pantalla completa (bloquea la pantalla).
const treads = Array.from({ length: 16 }, (_, index) => index * 22.5);
const spokes = [0, 72, 144, 216, 288];

export default function TyreLoader({ label, overlay = false }) {
  const loader = (
    <div className="tyre-loader" role="status" aria-live="polite">
      <svg className="tyre-spin" viewBox="0 0 100 100" aria-hidden="true">
        <circle cx="50" cy="50" r="44" className="tyre-rubber" />
        {treads.map((angle) => (
          <rect key={angle} x="46" y="3" width="8" height="9" rx="2" className="tyre-tread" transform={`rotate(${angle} 50 50)`} />
        ))}
        <circle cx="50" cy="50" r="27" className="tyre-rim" />
        {spokes.map((angle) => (
          <rect key={angle} x="47" y="26" width="6" height="20" rx="3" className="tyre-spoke" transform={`rotate(${angle} 50 50)`} />
        ))}
        <circle cx="50" cy="50" r="9" className="tyre-hub" />
      </svg>
      <p>{label}</p>
    </div>
  );
  return overlay ? <div className="loader-overlay">{loader}</div> : loader;
}
