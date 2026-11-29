import { useState } from 'react';
import { useT } from '../../i18n';
import { wearMap, wearPattern } from '../../wear';

// Lado de la foto con el interior: lo dice el worker (`wear_map.inner_side`, mirando dónde se ven el flanco y
// la llanta, que son los de fuera). Si no lo sabe, la regla del protocolo: en las ruedas derechas, a la derecha.
const RIGHT = ['dd', 'td'];
const NEW_MM = 8;
const LEGAL_MM = 1.6;
const GROOVES = [1 / 3, 2 / 3]; // dos surcos: tres nervios, uno por zona medida (interior, centro, exterior)
const ZONES = ['inner_mm', 'center_mm', 'outer_mm'];
const wearOf = (mm) => (NEW_MM - mm) / (NEW_MM - LEGAL_MM);

// Desgaste 0 (nuevo) → verde, 0,5 → amarillo, 1 (mínimo legal) → rojo.
function heat(value) {
  const v = Math.min(Math.max(value, 0), 1);
  const hue = v < 0.5 ? 145 - 190 * v : 50 - 100 * (v - 0.5);
  return `hsl(${hue} 78% 47%)`;
}

// mm en una posición t (0 = interior, 1 = exterior), interpolando entre las tres zonas medidas.
const mmAt = (depth, t) => (t <= 0.5
  ? depth.inner_mm + (depth.center_mm - depth.inner_mm) * t * 2
  : depth.center_mm + (depth.outer_mm - depth.center_mm) * (t - 0.5) * 2);

// Banda vista desde arriba: un nervio por zona, del color de su desgaste, con láminas y testigos en los surcos.
function TreadTop({ id, depth }) {
  const bounds = [0, ...GROOVES, 1];
  return (
    <svg className="tread-top" viewBox="0 0 300 84" aria-hidden="true">
      <defs>
        <pattern id={id + '-sipes'} width="16" height="84" patternUnits="userSpaceOnUse" patternTransform="skewX(-28)">
          <rect x="0" y="0" width="3" height="84" fill="#0006" />
        </pattern>
      </defs>
      <rect x="0" y="0" width="300" height="84" rx="12" fill="#1b1c1e" />
      {ZONES.map((zone, index) => {
        const from = bounds[index];
        const to = bounds[index + 1];
        const x = 8 + from * 284 + (from ? 6 : 0);
        const width = (to - from) * 284 - (from ? 6 : 0) - (to < 1 ? 6 : 0);
        return (
          <g key={zone}>
            <rect x={x} y="6" width={width} height="72" rx="6" fill={heat(wearOf(depth[zone]))} />
            <rect x={x} y="6" width={width} height="72" rx="6" fill={`url(#${id}-sipes)`} />
            <rect x={x} y="6" width={width} height="8" rx="4" fill="#ffffff22" />
          </g>
        );
      })}
      {/* Testigos de desgaste (TWI) en el fondo de los surcos */}
      {GROOVES.flatMap((groove) => [22, 62].map((y) => (
        <rect key={groove + '-' + y} x={8 + groove * 284 - 3} y={y} width="6" height="5" rx="1.5" fill="#55585e" />
      )))}
    </svg>
  );
}

// Corte del neumático: goma que queda en cada zona, a escala, con las líneas de nuevo y de mínimo legal.
function TreadSection({ depth, t }) {
  const base = 104;
  const scale = 10; // px por mm
  const steps = 48;
  const x = (u) => 14 + u * 272;
  const top = (u) => base - Math.max(mmAt(depth, u), 0) * scale;
  const ribs = [0, ...GROOVES].map((from, index) => [from + (from ? 0.02 : 0), [...GROOVES, 1][index] - (index < GROOVES.length ? 0.02 : 0)]);
  const legal = base - LEGAL_MM * scale;
  const fresh = base - NEW_MM * scale;
  return (
    <svg className="tread-section" viewBox="0 0 300 132" role="img" aria-label={t('section_label', {
      inner: depth.inner_mm, center: depth.center_mm, outer: depth.outer_mm })}>
      <path d={`M2 ${base + 14} Q2 ${base - 6} 14 ${base} L286 ${base} Q298 ${base - 6} 298 ${base + 14} Z`} fill="#3a3c40" />
      {ribs.map(([from, to]) => {
        const points = Array.from({ length: steps + 1 }, (_, i) => from + ((to - from) * i) / steps);
        const outline = points.map((u) => `${x(u)},${top(u)}`).join(' ');
        return (
          <polygon key={from} className="section-rib" points={`${x(from)},${base} ${outline} ${x(to)},${base}`}
            fill={heat(wearOf(mmAt(depth, (from + to) / 2)))} />
        );
      })}
      <line x1="10" x2="290" y1={fresh} y2={fresh} className="section-new" />
      <line x1="10" x2="290" y1={legal} y2={legal} className="section-legal" />
    </svg>
  );
}

// Desgaste de la banda de una rueda (depth.wear_map de ai/tyres: 4 × 6, columnas de interior a exterior).
// Compacto: banda dibujada y vida útil. Al tocarlo: corte del neumático y, si hay, la foto con el mapa encima.
export default function TreadHeatmap({ code, depth, photoUrl }) {
  const { t, lang } = useT();
  const [open, setOpen] = useState(false);
  // Informes anteriores al mapa de Eric: se calcula con los mm de las tres zonas.
  const measured = [depth.inner_mm, depth.center_mm, depth.outer_mm].every((value) => typeof value === 'number');
  const map = depth.wear_map?.values?.length ? depth.wear_map : measured ? wearMap(depth.inner_mm, depth.center_mm, depth.outer_mm) : null;
  if (!map || !measured) return null;
  const pattern = depth.wear_pattern ?? map.wear_pattern ?? wearPattern(depth.inner_mm, depth.center_mm, depth.outer_mm);
  const mm = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
  const columns = map.values[0].map((_, col) => map.values.reduce((sum, row) => sum + row[col], 0) / map.values.length);
  const minimum = Math.min(depth.inner_mm, depth.center_mm, depth.outer_mm);
  const life = Math.round(Math.min(Math.max((minimum - LEGAL_MM) / (NEW_MM - LEGAL_MM), 0), 1) * 100);
  const flip = map.inner_side ? map.inner_side === 'right' : RIGHT.includes(code);
  const [x, y, w, h] = map.tyre_bbox ?? [0, 0, 1, 1];

  return (
    <div className={'tread-heat' + (open ? ' open' : '')}>
      <div className="heat-head">
        <p className="heat-title">{t('heat_title')}</p>
        <span className={'life-chip ' + (life < 20 ? 'low' : life < 45 ? 'mid' : 'ok')}>{t('life_left', { n: life })}</span>
      </div>
      <button type="button" className="heat-toggle" aria-expanded={open}
        aria-label={t(open ? 'heat_close' : 'heat_open', { wheel: t(code) })} onClick={() => setOpen(!open)}>
        <TreadTop id={'tread-' + code} depth={depth} />
        <span className="heat-zones" aria-label={t('heat_zones')}>
          {ZONES.map((zone) => (
            <span key={zone}><small>{t(zone)}</small> {mm.format(depth[zone])} mm</span>
          ))}
        </span>
        {!open && <span className="heat-more">{t('heat_more')}</span>}
      </button>
      <p className={'heat-pattern ' + pattern}>{t('wear_' + pattern)}</p>
      {map.warnings?.includes('photo_caliper_mismatch') && <p className="hint">{t('photo_caliper_mismatch')}</p>}
      {open && (
        <div className="heat-detail">
          <p className="heat-subtitle">{t('section_title')}</p>
          <TreadSection depth={depth} t={t} />
          <p className="section-key" aria-hidden="true">
            <span><i className="key-new" />{t('heat_new')} · {mm.format(NEW_MM)} mm</span>
            <span><i className="key-legal" />{t('heat_legal')} · {mm.format(LEGAL_MM)} mm</span>
          </p>
          {photoUrl && (
            <>
              <p className="heat-subtitle">{t('tread_on_photo')}</p>
              <span className="heat-photo">
                <img src={photoUrl} alt={t('tread_photo', { wheel: t(code) })} />
                <span className="heat-overlay" style={{ left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' }}>
                  <span className="heat-grid" style={{ gridTemplateColumns: `repeat(${columns.length}, 1fr)` }}>
                    {map.values.flatMap((row, r) => (flip ? [...row].reverse() : row)
                      .map((value, c) => <span key={r + '-' + c} style={{ background: heat(value) }} />))}
                  </span>
                  <span className="heat-side start">{t(flip ? 'outer_mm' : 'inner_mm')}</span>
                  <span className="heat-side end">{t(flip ? 'inner_mm' : 'outer_mm')}</span>
                </span>
              </span>
            </>
          )}
          <p className="heat-legend" aria-hidden="true"><span>{t('heat_new')}</span><i /><span>{t('heat_legal')}</span></p>
          <button type="button" className="link heat-less" onClick={() => setOpen(false)}>{t('heat_less')}</button>
        </div>
      )}
    </div>
  );
}
