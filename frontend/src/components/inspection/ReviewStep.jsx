import { useState } from 'react';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import ConfirmDialog from '../common/ConfirmDialog';
import CarMap from './CarMap';
import TyreLoader from '../common/TyreLoader';
import TyreReview, { tyreNeedsReview } from './TyreReview';
import DamageReview from './DamageReview';

// Revisión final: corregir profundidades, elegir daños y confirmar.
// retake(code): vuelve al paso de esa rueda para repetir sus fotos (aviso de foto no válida o medida sin leer).
export default function ReviewStep({ inspection, busy, update, back, retake }) {
  const { t } = useT();
  const [confirming, setConfirming] = useState(false);
  const [asking, setAsking] = useState(false); // confirmar con cosas pendientes
  const ready = inspection.status === 'ready_for_review';
  const videoAnalysing = !['done', 'failed'].includes(inspection.video?.analysis_status); // se llega antes de que acabe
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
  const pendingDamages = mainDamages.filter((damage) => (damage.review_status || (damage.confirmed ? 'confirmed' : 'pending')) === 'pending');
  const pending = flaggedTyres.length + pendingDamages.length;
  const pendingText = [
    flaggedTyres.length && t(flaggedTyres.length === 1 ? 'pending_tyre' : 'pending_tyres', { count: flaggedTyres.length }),
    pendingDamages.length && t(pendingDamages.length === 1 ? 'pending_damage' : 'pending_damages', { count: pendingDamages.length }),
  ].filter(Boolean).join(t('and'));
  const firstPending = flaggedTyres.length ? 'review-' + flaggedTyres[0].code : pendingDamages.length ? 'damage-' + pendingDamages[0].id : null;
  function confirm(sure = false) {
    // La IA propone y el mecánico decide: confirmar con cosas sin mirar pide un segundo sí.
    if (pending && !sure) return setAsking(true);
    setAsking(false);
    navigator.vibrate?.(80);
    setConfirming(true);
    update('/confirm', 'POST', { send: false });
  }
  const renderTyre = (tyre) => (
    <TyreReview key={tyre.code} tyre={tyre} busy={busy}
      save={(depth) => update('/tyres/' + tyre.code, 'PATCH', { depth })}
      saveSpec={(spec) => update('/tyres/' + tyre.code + '/spec', 'PATCH', spec)}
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
    {asking && (
      <ConfirmDialog title={t('confirm_pending_title')} message={t('confirm_with_pending', { what: pendingText })}
        confirmLabel={t('confirm_anyway')} onConfirm={() => confirm(true)}
        onCancel={() => { setAsking(false); document.getElementById(firstPending)?.scrollIntoView({ behavior: 'smooth', block: 'center' }); }} />
    )}
    <section className="panel">
      <div className="review-summary">
        <CarMap status={Object.fromEntries(inspection.tyres.map((tyre) => [tyre.code, tyre.depth?.status ?? 'unknown']))} />
        <div>
          <h2>{t('review')}</h2>
          <p className="hint">{t('review_hint')}</p>
          {inspection.tyres.some((tyre) => tyre.analysis_status !== 'done') && <p className="hint">{t('review_manual_tyres')}</p>}
        </div>
      </div>
      {ready && (
        pending ? (
          <button type="button" className="review-verdict pending" role="status"
            onClick={() => document.getElementById(firstPending)?.scrollIntoView({ behavior: 'smooth', block: 'center' })}>
            {t('review_pending', { what: pendingText })} <span aria-hidden="true">↓</span>
          </button>
        ) : <p className="review-verdict ok" role="status">{t('review_all_ok')}</p>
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
      {videoAnalysing && <TyreLoader label={t('damages_coming')} />}
      {!videoAnalysing && inspection.damages.length === 0 && <p className="hint">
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
        <button disabled={busy || !ready} onClick={() => confirm()}>{t('confirm')}</button>
      </BottomBar>
    </section>
    </>
  );
}
