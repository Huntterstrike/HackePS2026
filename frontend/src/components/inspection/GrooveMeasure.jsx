import { useEffect, useState } from 'react';
import { useT } from '../../i18n';

// Revisión automática: la foto original de la ranura con las tres líneas que ha encontrado OpenCV
// (ai/tyres/groove_photo.py), como las marcaría el técnico, a lo largo de la ranura:
//   rojo = borde superior (arista del taco) · azul = canto del testigo · verde = nivel base (fondo)
// De la base al canto del testigo hay 1,6 mm: es la regla. De la base al borde superior, la profundidad.
// Se miden en horizontal, a media altura del testigo (la línea discontinua). Cada foto trae su incertidumbre
// (`sigma_mm`) y el prior de la rueda junta las tres ranuras dando más peso a las fotos más seguras.
const TWI_MM = 1.6;
// Priors como en ai/tyres/groove_photo.py: entre 1 y 8,5 mm, y en una rueda ±2 mm de las ranuras fiables.
const MIN_MM = 1;
const MAX_MM = 8.5;
const PRIOR_WINDOW_MM = 2;
const PRIOR_SD_MM = PRIOR_WINDOW_MM / 2;
const LINES = [['surface', 'line_surface', '#ff4d4d'], ['twi', 'line_twi', '#3d8bff'], ['floor', 'line_floor', '#3ccf7a']];

export function depthFromLines({ surface, twi, floor }, scale = 1) {
  const face = floor - twi;
  if (!face) return null;
  const ratio = (twi - surface) / face; // igual a izquierda o a derecha; negativo: superficie bajo el testigo
  if (!Number.isFinite(ratio) || ratio < -0.5) return null;
  const mm = TWI_MM * (1 + scale * ratio);
  return Math.round(Math.min(Math.max(mm, MIN_MM), MAX_MM) * 10) / 10;
}

// Prior de la rueda, como `apply_tyre_prior`: media de la rueda ponderada por 1/σ², cada ranura se acerca a
// ella tanto más cuanto menos segura es, como mucho ±2 mm y dentro de 1–8,5 mm; sin medida, la media.
export function applyTyrePrior(readings) {
  const measured = readings.filter((r) => r.depth_mm != null);
  if (!measured.length) return readings;
  const sigma = (r) => Math.max(r.sigma_mm ?? 1.5, 0.1);
  const weights = measured.map((r) => 1 / sigma(r) ** 2);
  const mean = measured.reduce((sum, r, i) => sum + r.depth_mm * weights[i], 0) / weights.reduce((a, b) => a + b, 0);
  const tau = 1 / PRIOR_SD_MM ** 2;
  return readings.map((r) => {
    const raw = r.depth_mm;
    let final = mean;
    if (raw != null) {
      const w = 1 / sigma(r) ** 2;
      final = measured.length > 1 ? (raw * w + mean * tau) / (w + tau) : raw;
    }
    final = Math.min(Math.max(final, mean - PRIOR_WINDOW_MM, MIN_MM), mean + PRIOR_WINDOW_MM, MAX_MM);
    final = Math.round(final * 10) / 10;
    return { ...r, depth_mm: final, raw_depth_mm: raw, prior: raw == null || Math.abs(final - raw) >= 0.05 };
  });
}

// Tamaño real de la foto, para dibujar las líneas en sus píxeles.
function useImageSize(url) {
  const [size, setSize] = useState(null);
  useEffect(() => {
    if (!url) return undefined;
    let alive = true;
    const image = new Image();
    image.onload = () => alive && setSize({ w: image.naturalWidth, h: image.naturalHeight });
    image.src = url;
    return () => { alive = false; };
  }, [url]);
  return size;
}

export default function GrooveMeasure({ reading, label, priorMm = null }) {
  const { t, lang } = useT();
  const size = useImageSize(reading.frame_url);
  const mm = new Intl.NumberFormat(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const lines = reading.lines;
  if (!reading.frame_url || !lines || !size) {
    return reading.frame_url && lines ? <figure className="groove-measure"><figcaption><span>{label}</span></figcaption></figure> : null;
  }
  const { w, h } = size;
  const slope = lines.slope ?? 0;
  const yMeasure = lines.y_measure ?? 0.5;
  const [y0, y1] = lines.y ?? [0.3, 0.7];
  const twiY = lines.twi_y ?? y0;
  // Zoom a la zona del testigo, con margen, conservando la proporción de la foto.
  const xs = [...LINES.map(([key]) => lines[key]),
    ...Object.values(lines.curves ?? {}).flat().map(([x]) => x)];
  const cx0 = Math.max(0, Math.min(...xs) - 0.14);
  const cx1 = Math.min(1, Math.max(...xs) + 0.14);
  const cy0 = Math.max(0, y0 - 0.03);
  const cy1 = Math.min(1, y1 + 0.03);
  const view = [cx0 * w, cy0 * h, (cx1 - cx0) * w, (cy1 - cy0) * h];
  const xAt = (key, y) => (lines[key] + (key === 'twi' ? 0 : slope * (y - yMeasure))) * w;

  // Lo que se ve en la leyenda: testigo (1,6 mm) + pared por encima = profundidad (la de la foto).
  const total = reading.depth_mm;
  const wall = total == null ? null : Math.max(0, total - TWI_MM);
  const stroke = Math.max(w, h) * 0.006;
  const shown = priorMm ?? total;

  return (
    <figure className="groove-measure">
      <figcaption>
        <span>{label}</span>
        <strong className={shown == null ? 'error-text' : undefined}>
          {shown == null ? t('groove_not_measured') : mm.format(shown) + ' mm'}
        </strong>
      </figcaption>
      <svg className="groove-frame" viewBox={view.join(' ')} preserveAspectRatio="xMidYMid meet"
        role="img" aria-label={t('groove_photo_alt', { label })}>
        <image href={reading.frame_url} x="0" y="0" width={w} height={h} />
        {/* Dónde se mide: a media altura de la cara del testigo. */}
        <line x1={view[0]} x2={view[0] + view[2]} y1={yMeasure * h} y2={yMeasure * h} className="groove-measure-row"
          strokeWidth={stroke / 3} />
        {LINES.map(([name, , colour]) => {
          // Curvas seguidas a lo largo de la ranura (la azul, paralela a la verde a 1,6 mm); si no hay, recta.
          const curve = lines.curves?.[name];
          if (curve?.length > 1) {
            return <polyline key={name} points={curve.map(([x, y]) => `${x * w},${y * h}`).join(' ')} fill="none"
              stroke={colour} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" />;
          }
          const ya = (name === 'twi' ? twiY : y0) * h;
          const yb = y1 * h;
          return <line key={name} x1={xAt(name, ya / h)} x2={xAt(name, yb / h)} y1={ya} y2={yb} stroke={colour}
            strokeWidth={stroke} strokeLinecap="round" />;
        })}
      </svg>
      <ul className="groove-legend">
        {LINES.map(([name, text, colour]) => (
          <li key={name}><span style={{ background: colour }} aria-hidden="true" />{t(text)}</li>
        ))}
      </ul>
      <p className="hint groove-formula">
        {wall == null ? t('groove_formula_hint')
          : t('groove_formula', { twi: mm.format(TWI_MM), wall: mm.format(wall), total: mm.format(total) })}
        {' '}
        {/* La «confianza» de la foto solo mide el error de situar cada borde, no si se ha elegido el borde
            bueno: con el mismo testigo da «alta» de 2 a 8 mm. Solo se avisa cuando una línea no se ha visto. */}
        {reading.confidence === 'low' && t('groove_check_lines')}
        {priorMm != null && ' ' + t('groove_prior_note', { mm: mm.format(priorMm) })}
      </p>
    </figure>
  );
}
