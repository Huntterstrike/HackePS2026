import { useT } from '../../i18n';
import DepthBadge from '../common/DepthBadge';
import DepthMeter from '../common/DepthMeter';

const zones = ['inner_mm', 'center_mm', 'outer_mm'];

// Tarjeta de una rueda en la revisión: el mecánico corrige las tres profundidades.
export default function TyreReview({ tyre, busy, save }) {
  const { t } = useT();
  const { depth, code } = tyre;
  return (
    <article className="tile">
      <h3><span className="wheel-code">{code}</span> {t(code)}</h3>
      <p className="hint">{tyre.spec?.raw_text}</p>
      {depth?.source === 'video_auto' && (
        <p className="hint"><span className="estimate-badge">{t('estimated_video')}</span>{' '}
          {depth.estimate?.confidence_label && t('confidence_of', { confidence: t('confidence_' + depth.estimate.confidence_label) })}</p>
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
