import { useState } from 'react';
import { useT } from '../../i18n';
import { wearMap, wearPattern } from '../../wear';

// En la foto de banda de las ruedas derechas el interior queda a la derecha (ai/tyres/README.md).
const RIGHT = ['dd', 'td'];

// Desgaste 0 (nuevo) → verde, 0,5 → amarillo, 1 (mínimo legal) → rojo.
function heat(value) {
  const v = Math.min(Math.max(value, 0), 1);
  const hue = v < 0.5 ? 145 - 190 * v : 50 - 100 * (v - 0.5);
  return `hsl(${hue} 78% 47%)`;
}

// Mapa de calor del desgaste de la banda (depth.wear_map de ai/tyres: 4 × 6, columnas de interior a exterior).
// Pequeño en la ficha de la rueda; al tocarlo se amplía encima de la foto real de la banda.
export default function TreadHeatmap({ code, depth, photoUrl }) {
  const { t, lang } = useT();
  const [open, setOpen] = useState(false);
  // Informes anteriores al mapa de Eric: se calcula con los mm de las tres zonas.
  const measured = [depth.inner_mm, depth.center_mm, depth.outer_mm].every((value) => typeof value === 'number');
  const map = depth.wear_map?.values?.length ? depth.wear_map : measured ? wearMap(depth.inner_mm, depth.center_mm, depth.outer_mm) : null;
  if (!map) return null;
  const pattern = depth.wear_pattern ?? map.wear_pattern ?? (measured && wearPattern(depth.inner_mm, depth.center_mm, depth.outer_mm));
  const mm = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
  const onPhoto = open && Boolean(photoUrl);
  const flip = onPhoto && RIGHT.includes(code);
  const grid = (
    <span className="heat-grid" style={{ gridTemplateColumns: `repeat(${map.values[0].length}, 1fr)` }}>
      {map.values.flatMap((row, r) => (flip ? [...row].reverse() : row)
        .map((value, c) => <span key={r + '-' + c} style={{ background: heat(value) }} />))}
    </span>
  );
  const [x, y, w, h] = map.tyre_bbox ?? [0, 0, 1, 1];
  const sides = flip ? ['outer_mm', 'inner_mm'] : ['inner_mm', 'outer_mm'];

  return (
    <div className="tread-heat">
      <p className="heat-title">{t('heat_title')}</p>
      <button type="button" className={'heat-toggle' + (open ? ' open' : '')} aria-expanded={open}
        aria-label={t(open ? 'heat_close' : 'heat_open', { wheel: t(code) })} onClick={() => setOpen(!open)}>
        {onPhoto ? (
          <span className="heat-photo">
            <img src={photoUrl} alt={t('tread_photo', { wheel: t(code) })} />
            <span className="heat-overlay" style={{ left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' }}>
              {grid}
              <span className="heat-side start">{t(sides[0])}</span>
              <span className="heat-side end">{t(sides[1])}</span>
            </span>
          </span>
        ) : <span className="heat-tread">{grid}</span>}
      </button>
      <div className="heat-zones" aria-label={t('heat_zones')}>
        {['inner_mm', 'center_mm', 'outer_mm'].map((zone) => (
          <span key={zone}><small>{t(zone)}</small> {mm.format(depth[zone])} mm</span>
        ))}
      </div>
      {pattern && <p className={'heat-pattern ' + pattern}>{t('wear_' + pattern)}</p>}
      {map.warnings?.includes('photo_caliper_mismatch') && <p className="hint">{t('photo_caliper_mismatch')}</p>}
      {open && <p className="heat-legend" aria-hidden="true"><span>{t('heat_new')}</span><i /><span>{t('heat_legal')}</span></p>}
    </div>
  );
}
