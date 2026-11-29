import { useT } from '../../i18n';
import DepthBadge from '../common/DepthBadge';
import DepthMeter from '../common/DepthMeter';

const zones = ['inner_mm', 'center_mm', 'outer_mm'];
// Avisos del worker de neumáticos (tyre.warnings) que ve el mecánico; dot_from_ai va junto al DOT.
const NOTES = ['twi_at_surface', 'size_not_read', 'dot_not_found', 'invalid_image', 'low_quality_image'];
const SIDEWALL_TYPES = ['crack', 'cut', 'bulge', 'puncture', 'abrasion'];

// Años del neumático según su DOT (semana y año de fabricación).
const dotAge = (dot) => dot.age_years ?? Math.max(0, (Date.now() - new Date(dot.year, 0, 1 + (dot.week - 1) * 7)) / 31557600000);

// Tarjeta de una rueda en la revisión: medida y DOT leídos, avisos de la IA, estado del flanco (orientativo) y
// las tres profundidades, que el mecánico corrige.
export default function TyreReview({ tyre, busy, save }) {
  const { t, lang } = useT();
  const { depth, code } = tyre;
  const warnings = tyre.warnings ?? [];
  const dot = tyre.spec?.dot;
  const sidewall = tyre.sidewall_condition;
  // El flanco es orientativo: solo se avisa si la IA ve algo, para que el mecánico lo compruebe.
  const findings = ['warning', 'damaged'].includes(sidewall?.status)
    ? (sidewall.findings?.length ? sidewall.findings : [{ type: 'other' }]) : [];
  return (
    <article className="tile">
      <h3><span className="wheel-code">{code}</span> {t(code)}</h3>
      <p className="hint">{tyre.spec?.raw_text}</p>
      {dot?.year && (
        <p className="tyre-dot">
          {t('dot_label', { week: String(dot.week).padStart(2, '0'), year: dot.year })}
          {' · '}{t('dot_age', { n: new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }).format(dotAge(dot)) })}
          {warnings.includes('dot_from_ai') && <span className="ai-chip" title={t('warn_dot_from_ai')}>{t('ai_confirm')}</span>}
        </p>
      )}
      {NOTES.filter((note) => warnings.includes(note)).map((note) => (
        <p key={note} className={'tyre-note' + (note === 'twi_at_surface' ? ' danger' : '')}>{t('warn_' + note)}</p>
      ))}
      {findings.length > 0 && (
        <div className="sidewall-note">
          {findings.map((finding, index) => (
            <p key={index}>{t('sidewall_finding', { type: t('sidewall_' + (SIDEWALL_TYPES.includes(finding.type) ? finding.type : 'other')) })}</p>
          ))}
          <small>{t('sidewall_hint')}</small>
        </div>
      )}
      {depth && <><DepthBadge depth={depth} /><DepthMeter depth={depth} /></>}
      <form onSubmit={(event) => {
        event.preventDefault();
        const numbers = new FormData(event.currentTarget);
        save(Object.fromEntries(zones.map((key) => [key, Number(numbers.get(key))])));
      }}>
        {/* La key reinicia los inputs cuando el backend devuelve valores nuevos. */}
        <div className="zone-fields" key={zones.map((key) => depth?.[key]).join(',')}>
          {zones.map((key) => (
            <label key={key}>
              {t(key)}
              <input name={key} type="number" inputMode="decimal" min="0" max="30" step="0.01"
                defaultValue={depth?.[key]} required />
            </label>
          ))}
        </div>
        <button className="secondary" disabled={busy}>{t('save_wheel')}</button>
      </form>
    </article>
  );
}
