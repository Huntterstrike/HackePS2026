import { useState } from 'react';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import CarMap from './CarMap';
import TyreLoader from '../common/TyreLoader';
import TyreReview, { tyreNeedsReview } from './TyreReview';
import DamageReview from './DamageReview';

// Revisión final: corregir profundidades, elegir daños y confirmar.
// retake(code): vuelve al paso de esa rueda para repetir sus fotos (aviso de foto no válida o medida sin leer).
export default function ReviewStep({ inspection, busy, update, back, retake }) {
  const { t } = useT();
  const [confirming, setConfirming] = useState(false);
  const ready = inspection.status === 'ready_for_review';
  const mainDamages = [];
  const secondaryDamages = [];
  for (const damage of inspection.damages) {
    const decision = damage.gemini_review?.decision;
    const needsSecondaryReview = !damage.confirmed && (decision === 'discarded' || (damage.review_only && decision !== 'visible'));
    (needsSecondaryReview ? secondaryDamages : mainDamages).push(damage);
  }
  // Revisión de un vistazo: arriba cuántas cosas hay que mirar; las ruedas sin avisos van plegadas.
  const flaggedTyres = inspection.tyres.filter(tyreNeedsReview);
  const okTyres = inspection.tyres.filter((tyre) => !tyreNeedsReview(tyre));
  const pending = flaggedTyres.length + mainDamages.filter((damage) => (damage.review_status || (damage.confirmed ? 'confirmed' : 'pending')) === 'pending').length;
  const renderTyre = (tyre) => (
    <TyreReview key={tyre.code} tyre={tyre} busy={busy}
      save={(depth) => update('/tyres/' + tyre.code, 'PATCH', { depth })}
      reviewSidewall={(confirmed) => update('/tyres/' + tyre.code + '/sidewall', 'PATCH', { confirmed })}
      retake={retake} />
  );
  const renderDamage = (damage) => (
    <DamageReview key={damage.id} damage={damage} busy={busy}
      save={(body) => update('/damages/' + damage.id, 'PATCH', body)} />
  );
  return (
    <>
    {/* Fuera del panel para que no le afecte la animación de entrada del paso */}
    {confirming && busy && <TyreLoader overlay label={t('generating_report')} />}
    <section className="panel">
      <div className="review-summary">
        <CarMap status={Object.fromEntries(inspection.tyres.map((tyre) => [tyre.code, tyre.depth?.status ?? 'unknown']))} />
        <div>
          <h2>{t('review')}</h2>
          <p className="hint">{t('review_hint')}</p>
          {!ready && <p className="hint">{t('review_manual_tyres')}</p>}
        </div>
      </div>
      {ready && (
        <p className={'review-verdict ' + (pending ? 'pending' : 'ok')} role="status">
          {pending ? t('review_pending', { count: pending }) : t('review_all_ok')}
        </p>
      )}
      {flaggedTyres.length > 0 && <div className="wheel-grid">{flaggedTyres.map(renderTyre)}</div>}
      {okTyres.length > 0 && (
        <details className="tyres-ok">
          <summary>✓ {t('tyres_ok', { count: okTyres.length })}</summary>
          <div className="wheel-grid">{okTyres.map(renderTyre)}</div>
        </details>
      )}
      <h3>{t('damages')}</h3>
      {['partial', 'unavailable'].includes(inspection.video?.gemini_status) && (
        <p className="hint" role="status">{t('video_gemini_partial')}</p>
      )}
      {inspection.damages.length === 0 && <p className="hint">
        {t(inspection.video?.analysis_status === 'failed' ? 'video_failed_review' : 'no_damages')}
      </p>}
      {mainDamages.map(renderDamage)}
      {secondaryDamages.length > 0 && (
        <details className="damage-secondary">
          <summary>{t('secondary_damages', { count: secondaryDamages.length })}</summary>
          {secondaryDamages.map(renderDamage)}
        </details>
      )}
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={busy || !ready} onClick={() => { navigator.vibrate?.(80); setConfirming(true); update('/confirm', 'POST', { send: false }); }}>{t('confirm')}</button>
      </BottomBar>
    </section>
    </>
  );
}
