import { useState } from 'react';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import CarMap from './CarMap';
import TyreLoader from '../common/TyreLoader';
import TyreReview from './TyreReview';

// Revisión final: corregir profundidades, elegir daños y confirmar.
export default function ReviewStep({ inspection, busy, update, back }) {
  const { t } = useT();
  const [confirming, setConfirming] = useState(false);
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
        </div>
      </div>
      <div className="wheel-grid">
        {inspection.tyres.map((tyre) => (
          <TyreReview key={tyre.code} tyre={tyre} busy={busy}
            save={(depth) => update('/tyres/' + tyre.code, 'PATCH', { depth })} />
        ))}
      </div>
      <h3>{t('damages')}</h3>
      {inspection.damages.length === 0 && <p className="hint">{t('no_damages')}</p>}
      {inspection.damages.map((damage) => (
        <label key={damage.id} className="check">
          <input type="checkbox" checked={damage.confirmed} disabled={busy}
            onChange={(event) => update('/damages/' + damage.id, 'PATCH', { confirmed: event.target.checked })} />
          <span>{damage.description}<small className="hint"> · {t('include')}</small></span>
        </label>
      ))}
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={busy} onClick={() => { navigator.vibrate?.(80); setConfirming(true); update('/confirm', 'POST', { send: false }); }}>{t('confirm')}</button>
      </BottomBar>
    </section>
    </>
  );
}
