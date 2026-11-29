import { useRef, useState } from 'react';
import { useT } from '../../i18n';

// Revisión automática: foto de cerca del testigo de una ranura, enderezada por el backend
// (ai/tyres/groove_photo.py), con las tres líneas que ha encontrado OpenCV. El técnico las arrastra si no
// cuadran y los mm se recalculan con la misma fórmula: el testigo mide 1,6 mm y hace de regla.
const TWI_MM = 1.6;
const LINES = [['surface', 'line_surface'], ['twi', 'line_twi'], ['floor', 'line_floor']];
// Priors como en ai/tyres/groove_photo.py: entre 1 y 8,5 mm, y en una rueda ±2 mm de las ranuras fiables.
const MIN_MM = 1;
const MAX_MM = 8.5;
const PRIOR_WINDOW_MM = 2;

export function depthFromLines({ surface, twi, floor }, scale = 1) {
  const face = floor - twi;
  if (!(face > 0) || twi - surface < -0.5 * face) return null;
  const mm = TWI_MM * (1 + scale * ((twi - surface) / face)); // negativo: superficie bajo el testigo
  return Math.round(Math.min(Math.max(mm, MIN_MM), MAX_MM) * 10) / 10;
}

// Prior de la rueda (`apply_tyre_prior`): fiable = confianza alta o líneas colocadas por el técnico. Las
// demás se recortan a ±2 mm de la mediana de las fiables y, si alguna línea se supuso, toman esa mediana.
export function applyTyrePrior(readings) {
  const trusted = (r) => r.confidence === 'high' || r.adjusted;
  const anchors = readings.filter((r) => r.depth_mm != null && trusted(r)).map((r) => r.depth_mm).sort((a, b) => a - b);
  if (!anchors.length) return readings;
  const middle = anchors.length / 2;
  const anchor = anchors.length % 2 ? anchors[Math.floor(middle)] : (anchors[middle - 1] + anchors[middle]) / 2;
  return readings.map((r) => {
    if (trusted(r)) return r;
    const guessed = (r.warnings ?? []).some((w) => w.endsWith('_not_found'));
    if (r.depth_mm == null || guessed) return { ...r, depth_mm: Math.round(anchor * 10) / 10, prior: true };
    const low = Math.max(anchor - PRIOR_WINDOW_MM, MIN_MM);
    const high = Math.min(anchor + PRIOR_WINDOW_MM, MAX_MM);
    const clipped = Math.round(Math.min(Math.max(r.depth_mm, low), high) * 10) / 10;
    return clipped === r.depth_mm ? r : { ...r, depth_mm: clipped, prior: true };
  });
}

export default function GrooveMeasure({ reading, label, onChange, priorMm = null }) {
  const { t, lang } = useT();
  const box = useRef(null);
  const [dragging, setDragging] = useState(null);
  const mm = new Intl.NumberFormat(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const lines = reading.lines;

  function move(event) {
    if (!dragging || !box.current) return;
    const rect = box.current.getBoundingClientRect();
    const y = Math.min(Math.max((event.clientY - rect.top) / rect.height, 0), 1);
    const next = { ...lines, [dragging]: Math.round(y * 1000) / 1000 };
    onChange({ ...reading, lines: next, depth_mm: depthFromLines(next, reading.scale), adjusted: true });
  }

  // Con el teclado: cada línea es un deslizador vertical (flechas arriba/abajo, 0,5 % por pulsación).
  function key(name, event) {
    const delta = { ArrowUp: -0.005, ArrowDown: 0.005 }[event.key];
    if (!delta) return;
    event.preventDefault();
    const next = { ...lines, [name]: Math.min(Math.max(lines[name] + delta, 0), 1) };
    onChange({ ...reading, lines: next, depth_mm: depthFromLines(next, reading.scale), adjusted: true });
  }

  return (
    <figure className="groove-measure">
      <figcaption>
        <span>{label}</span>
        <strong className={reading.depth_mm == null && priorMm == null ? 'error-text' : undefined}>
          {priorMm != null
            ? t('groove_prior', { mm: mm.format(priorMm) })
            : reading.depth_mm == null ? t('groove_not_measured') : mm.format(reading.depth_mm) + ' mm'}
        </strong>
      </figcaption>
      {reading.frame_url && lines ? (
        <div className="groove-frame" ref={box} onPointerMove={move}
          onPointerUp={() => setDragging(null)} onPointerCancel={() => setDragging(null)}>
          <img src={reading.frame_url} alt={t('groove_photo_alt', { label })} draggable="false" />
          {LINES.map(([name, text]) => (
            <div key={name} className={'groove-line ' + name + (dragging === name ? ' active' : '')}
              style={{ top: lines[name] * 100 + '%' }} role="slider" tabIndex={0} aria-label={t(text)}
              aria-orientation="vertical" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(lines[name] * 100)}
              onKeyDown={(event) => key(name, event)}
              onPointerDown={(event) => {
                event.preventDefault();
                try { event.currentTarget.parentElement.setPointerCapture(event.pointerId); } catch { /* sin captura también sirve */ }
                setDragging(name);
              }}>
              <span>{t(text)}</span>
            </div>
          ))}
        </div>
      ) : null}
      {reading.warnings?.length > 0 && <p className="hint">{t('groove_check_lines')}</p>}
    </figure>
  );
}
