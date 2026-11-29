import { useState } from 'react';
import { useT } from '../../i18n';
import { damagePartIds, damageTemplate, formatDamage, isGeneratedDamage, partName } from '../../localizedCopy';

export default function DamageReview({ damage, busy, save }) {
  const { t, lang } = useT();
  const suggestion = damage.gemini_review;
  const status = damage.review_status || (damage.confirmed ? 'confirmed' : 'pending');
  const useSuggestion = suggestion?.decision === 'visible' && status === 'pending' && !damage.reviewed_by;
  const initialPart = useSuggestion && damagePartIds.includes(suggestion.part) ? suggestion.part : damage.part;
  const [index, setIndex] = useState(0);
  const [part, setPart] = useState(damagePartIds.includes(initialPart) ? initialPart : '');
  const [edited, setEdited] = useState(null);
  const template = { ...damageTemplate(damage, useSuggestion ? suggestion : null), part };
  const generated = edited === null && (useSuggestion || isGeneratedDamage(damage));
  const description = edited ?? (generated ? formatDamage(template, t) : damage.description);
  const source = (damage.evidence_views || []).filter((view) => view.url);
  const selected = source[index] || source[0];
  const disabled = busy || status !== 'pending';
  const seconds = new Intl.NumberFormat(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const displayTime = (view) => view.timestamp_s == null ? null : seconds.format(view.timestamp_s) + ' s';

  return (
    <article className="damage-review" id={'damage-' + damage.id}>
      <div className="damage-review-head">
        <strong>{partName(part, t)}</strong>
        <span>{t('damage_status_' + status)}</span>
      </div>
      {selected && <>
        <figure>
          <img src={selected.url} alt={t('damage_frame')} loading="lazy" />
          <figcaption>{displayTime(selected)}</figcaption>
        </figure>
        {source.length > 1 && <div className="damage-views">
          {source.map((view, position) => <button key={view.id || position} type="button" className="secondary"
            aria-pressed={position === index} onClick={() => setIndex(position)}>{displayTime(view)}</button>)}
        </div>}
      </>}
      <label>{t('damage_part')}
        <select disabled={disabled} value={part} onChange={(event) => setPart(event.target.value)}>
          <option value="">{t('damage_unknown_part')}</option>
          {damagePartIds.map((partId) => <option key={partId} value={partId}>{partName(partId, t)}</option>)}
        </select>
      </label>
      <label>{t('damage_description')}
        <textarea disabled={disabled} rows="2" maxLength="300" value={description}
          onChange={(event) => setEdited(event.target.value)} />
      </label>
      <div className="damage-views">
        {status === 'pending' ? <>
          <button type="button" disabled={busy || !description.trim()} onClick={() => save({
            status: 'confirmed', part: part || null, description, description_generated: generated,
            description_type: generated ? template.type : null,
            description_location: generated ? template.location : null,
          })}>{t('damage_confirm')}</button>
          <button type="button" className="secondary" disabled={busy}
            onClick={() => save({ status: 'discarded' })}>{t('damage_discard')}</button>
        </> : <button type="button" className="secondary" disabled={busy}
          onClick={() => save({ status: 'pending' })}>{t('damage_reopen')}</button>}
      </div>
    </article>
  );
}
