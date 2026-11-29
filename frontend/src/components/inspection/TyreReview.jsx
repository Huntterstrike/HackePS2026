import { useT } from '../../i18n';
import DepthBadge from '../common/DepthBadge';
import DepthMeter from '../common/DepthMeter';

const zones = ['inner_mm', 'center_mm', 'outer_mm'];
const FINDINGS = ['crack', 'cut', 'bulge', 'puncture', 'abrasion', 'other'];

// ¿Hay algo que el mecánico deba mirar? Sin medida, a cambiar, aviso que pide actuar o flanco sin decidir.
export function tyreNeedsReview(tyre) {
  const warnings = tyre.warnings ?? [];
  const measured = ['manual', 'caliper_audio'].includes(tyre.depth?.source); // foto mala, pero el mecánico ha medido
  return !tyre.depth || ['replace', 'illegal'].includes(tyre.depth.status) || tyre.simulated
    || (!measured && ['invalid_image', 'low_quality_image'].some((name) => warnings.includes(name)))
    || ['size_not_read', 'twi_at_surface'].some((name) => warnings.includes(name))
    || (['warning', 'damaged'].includes(tyre.sidewall_condition?.status) && !tyre.sidewall_review);
}

// Tarjeta de una rueda en la revisión: el mecánico corrige las tres profundidades y, si la IA ha marcado
// algo en el flanco, lo confirma o lo descarta (solo lo confirmado llega al informe del cliente).
// Avisos del worker (docs/CONTRATO.md): cada uno con qué hacer; si es la foto, `retake` vuelve a esa rueda.
// saveSpec({size, dot}): medida y DOT a mano cuando la IA no los lee, ni repitiendo la foto.
export default function TyreReview({ tyre, busy, save, saveSpec, reviewSidewall, retake }) {
  const { t } = useT();
  const { depth, code } = tyre;
  const warnings = tyre.warnings ?? [];
  const has = (name) => warnings.includes(name);
  const photoProblem = has('invalid_image') || has('low_quality_image');
  // La medida sin el DOT (el DOT va en su propia línea, legible).
  const size = (tyre.spec?.raw_text ?? '').replace(/\s*DOT\s*\d{3,4}\s*$/i, '');
  const dot = tyre.spec?.dot;
  const notices = [
    tyre.simulated && ['bad', 'warning_simulated', true],
    photoProblem && ['bad', 'warning_photo', true],
    !photoProblem && has('size_not_read') && ['plan', 'warning_size_not_read', true],
    has('twi_at_surface') && ['bad', 'warning_twi', false],
    has('dot_not_found') && ['info', 'warning_dot_not_found', false],
  ].filter(Boolean);
  const sidewall = tyre.sidewall_condition;
  const flagged = ['warning', 'damaged'].includes(sidewall?.status);
  const findings = [...new Set((sidewall?.findings ?? []).map((item) => (FINDINGS.includes(item.type) ? item.type : 'other')))]
    .map((type) => t('finding_' + type)).join(', ') || t('finding_other');
  const review = tyre.sidewall_review; // 'confirmed' | 'dismissed' | null
  const missingSpec = !size || !dot?.week || photoProblem;
  return (
    <article className="tile" id={'review-' + code}>
      <h3><span className="wheel-code">{code}</span> {t(code)}</h3>
      {size && <p className="hint">{size}</p>}
      {dot?.week && dot?.year && (
        <p className="hint">
          {t('dot_date', { week: dot.week, year: dot.year, age: Math.floor(dot.age_years ?? 0) })}
          {has('dot_from_ai') && <> <span className="estimate-badge dot-badge">{t('dot_from_ai')}</span></>}
        </p>
      )}
      {notices.length > 0 && (
        <ul className="tyre-warnings">
          {notices.map(([level, key, photo]) => (
            <li key={key} className={level}>
              {t(key)}
              {photo && retake && (
                <button type="button" className="secondary" disabled={busy} onClick={() => retake(code)}>{t('retake_photos')}</button>
              )}
            </li>
          ))}
        </ul>
      )}
      {saveSpec && missingSpec && (
        <form className="manual-spec" onSubmit={(event) => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          saveSpec({ size: fields.get('size').trim() || null, dot: fields.get('dot').trim() || null });
        }}>
          <p className="hint">{t('manual_spec_hint')}</p>
          <div className="manual-spec-fields" key={size + (dot?.week ?? '')}>
            <label>{t('manual_size')}
              <input name="size" defaultValue={size} placeholder="205/55 R16 91V" maxLength={40} autoCapitalize="characters" />
            </label>
            <label>{t('manual_dot')}
              <input name="dot" defaultValue={dot?.week ? String(dot.week).padStart(2, '0') + String(dot.year).slice(2) : ''}
                placeholder="3423" inputMode="numeric" pattern="\d{4}" maxLength={4} />
            </label>
          </div>
          <button className="secondary" disabled={busy}>{t('manual_spec_save')}</button>
        </form>
      )}
      {['video_auto', 'photo_auto'].includes(depth?.source) && (
        <p className="hint"><span className="estimate-badge">{t(depth.source === 'photo_auto' ? 'estimated_photo' : 'estimated_video')}</span>{' '}
          {depth.source === 'photo_auto' ? t('photo_estimate_note')
            : depth.estimate?.confidence_label && t('confidence_of', { confidence: t('confidence_' + depth.estimate.confidence_label) })}</p>
      )}
      {depth && <><DepthBadge depth={depth} /><DepthMeter depth={depth} /></>}
      {flagged && reviewSidewall && (
        <div className={'sidewall-check' + (review ? ' ' + review : '')}>
          <p>{t('sidewall_ai', { findings })}</p>
          <p className="hint" role="status">{t(review ? 'sidewall_' + review : 'sidewall_question')}</p>
          <div className="sidewall-actions">
            <button type="button" className="secondary" disabled={busy || review === 'confirmed'}
              onClick={() => reviewSidewall(true)}>{t('sidewall_confirm')}</button>
            <button type="button" className="secondary" disabled={busy || review === 'dismissed'}
              onClick={() => reviewSidewall(false)}>{t('sidewall_dismiss')}</button>
          </div>
        </div>
      )}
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
