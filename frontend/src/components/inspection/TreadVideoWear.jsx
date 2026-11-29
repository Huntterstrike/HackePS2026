import { useT } from '../../i18n';

// Revisión automática: el fotograma del vídeo de la banda (enderezado y recortado a la banda por el backend,
// `overlay` de ai/tyres/tread_video.py) con el desgaste pintado encima: una columna por ranura, partida en las
// franjas medidas a lo largo de la banda, del color de sus mm. Se ve de un vistazo si se gasta más el centro
// o los lados.
const NEW_MM = 8;
const LEGAL_MM = 1.6;
const wear = (mm) => Math.min(Math.max((NEW_MM - mm) / (NEW_MM - LEGAL_MM), 0), 1);

// Desgaste 0 (nuevo) → verde, 0,5 → amarillo, 1 (mínimo legal) → rojo (como el mapa de calor del informe).
function heat(value) {
  const hue = value < 0.5 ? 145 - 190 * value : 50 - 100 * (value - 0.5);
  return `hsl(${hue} 78% 47%)`;
}

export default function TreadVideoWear({ code, overlay, frameUrl, pattern }) {
  const { t, lang } = useT();
  const grooves = overlay?.grooves ?? [];
  if (!frameUrl || grooves.length === 0) return null;
  const mm = new Intl.NumberFormat(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const [x0, x1] = overlay.band ?? [0, 1];
  // Cada ranura pinta desde la mitad del camino a la anterior hasta la mitad del camino a la siguiente.
  const edges = [x0, ...grooves.slice(1).map((groove, i) => (grooves[i].x + groove.x) / 2), x1];
  const rows = overlay.rows ?? 4;
  const sides = overlay.inner_side === 'right' ? ['tread_outer', 'tread_inner'] : ['tread_inner', 'tread_outer'];
  return (
    <figure className="tread-wear">
      <figcaption className="heat-subtitle">{t('tread_overlay_title')}</figcaption>
      <div className="tread-wear-frame">
        <img src={frameUrl} alt={t('tread_overlay_alt', { wheel: t(code) })} />
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {grooves.map((groove, i) => {
            const left = edges[i] * 100;
            const width = (edges[i + 1] - edges[i]) * 100;
            return Array.from({ length: rows }, (_, row) => (
              <rect key={i + '-' + row} x={left} y={(row * 100) / rows} width={width} height={100 / rows}
                fill={heat(wear(groove.strips?.[row] ?? groove.mm))} className="tread-wear-cell" />
            )).concat(
              <rect key={i + '-groove'} x={(groove.x - groove.width / 2) * 100} y="0" width={groove.width * 100} height="100"
                className="tread-wear-groove" />,
            );
          })}
        </svg>
        {grooves.map((groove, i) => (
          <span key={i} className="tread-wear-mm" style={{ left: groove.x * 100 + '%' }}>{mm.format(groove.mm)}</span>
        ))}
      </div>
      {overlay.inner_side && (
        <div className="tread-wear-sides"><span>{t(sides[0])}</span><span>{t(sides[1])}</span></div>
      )}
      {pattern && <p className={'heat-pattern ' + pattern}>{t('wear_' + pattern)}</p>}
    </figure>
  );
}
