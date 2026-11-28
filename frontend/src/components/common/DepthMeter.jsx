import { useT } from '../../i18n';

const MAX_MM = 8; // escala del medidor: un neumático nuevo ronda los 8 mm
const pct = (mm) => Math.min(mm / MAX_MM, 1) * 100 + '%';

// Barra de profundidad con marcas en el mínimo legal (1,6 mm) y en 3 mm; el color sale de depth.status.
// Decorativa: el valor y el estado ya los lee DepthBadge.
export default function DepthMeter({ depth }) {
  const { lang } = useT();
  const mm = new Intl.NumberFormat(lang);
  return (
    <div className={'depth-meter ' + depth.status} aria-hidden="true">
      <span className="depth-meter-fill" style={{ width: pct(depth.min_mm) }} />
      <span className="depth-meter-mark legal" style={{ left: pct(1.6) }}><small>{mm.format(1.6)}</small></span>
      <span className="depth-meter-mark" style={{ left: pct(3) }}><small>{mm.format(3)}</small></span>
    </div>
  );
}
