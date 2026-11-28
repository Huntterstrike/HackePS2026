import { lazy, Suspense, useMemo, useState } from 'react';
import { useT } from '../../i18n';
import { displayedDamage } from '../../localizedCopy';
import { damageLevel, hasAnchor } from './damage';

// three.js solo se descarga al abrir un informe.
const Car3D = lazy(() => import('./Car3D'));
const LEVELS = ['low', 'medium', 'high'];

// Daños de carrocería que el mecánico confirmó: coche 3D con un punto por daño, la foto del elegido y la lista.
export default function DamageList({ damages: confirmed, vehicle }) {
  const { t } = useT();
  // Los informes anteriores al modelo 3D no traen id.
  const damages = useMemo(() => confirmed.map((damage, index) => ({
    ...damage, id: damage.id ?? String(index), description: displayedDamage(damage, t),
  })), [confirmed, t]);
  const [selected, setSelected] = useState(null);
  const current = damages.find((damage) => damage.id === selected);
  const box = current?.evidence?.bbox;

  return (
    <>
      <h2 className="report-damages">{t('body')}</h2>
      <Suspense fallback={<span className="skeleton car3d" />}>
        <Car3D damages={damages} selected={current && hasAnchor(current) ? selected : null} onSelect={setSelected}
          body={vehicle?.body_type} color={vehicle?.color} label={t('car3d_label', { n: damages.filter(hasAnchor).length })}>
          {current && hasAnchor(current) && (
            <>
              <span className={'comic-title ' + damageLevel(current)}>{t('level_' + damageLevel(current))}</span>
              <button type="button" className="comic-close" aria-label={t('close')} onClick={() => setSelected(null)}>✕</button>
              {current.evidence?.url && (
                <div className="damage-photo">
                  <img src={current.evidence.url} alt={t('damage_photo', { description: current.description })} />
                  {box && <span className="damage-box" style={{ left: box[0] * 100 + '%', top: box[1] * 100 + '%',
                    width: box[2] * 100 + '%', height: box[3] * 100 + '%' }} />}
                </div>
              )}
              <p>{current.description}</p>
            </>
          )}
        </Car3D>
      </Suspense>
      {damages.length > 0 ? (
        <>
          <p className="hint car3d-hint">{t('car3d_hint')}</p>
          <ul className="damage-legend" aria-hidden="true">
            {LEVELS.map((level) => <li key={level}><span className={'level-dot ' + level} />{t('level_' + level)}</li>)}
          </ul>
          {/* Sin pieza no hay punto donde anclar el bocadillo: la foto va debajo del coche. */}
          {current && !hasAnchor(current) && (
            <figure className="damage-card" aria-live="polite">
              {current.evidence?.url && (
                <div className="damage-photo">
                  <img src={current.evidence.url} alt={t('damage_photo', { description: current.description })} />
                  {box && <span className="damage-box" style={{ left: box[0] * 100 + '%', top: box[1] * 100 + '%',
                    width: box[2] * 100 + '%', height: box[3] * 100 + '%' }} />}
                </div>
              )}
              <figcaption><span className={'level-dot ' + damageLevel(current)} />{current.description}</figcaption>
            </figure>
          )}
          <ul className="damage-items">
            {damages.map((damage) => (
              <li key={damage.id}>
                <button type="button" aria-pressed={damage.id === selected} onClick={() => {
                  setSelected(damage.id);
                  if (hasAnchor(damage)) document.querySelector('.car3d-wrap')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                }}>
                  <span className={'level-dot ' + damageLevel(damage)} />
                  <span>{damage.description}{!hasAnchor(damage) && <small className="hint"> · {t('no_part')}</small>}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : <p>{t('no_confirmed')}</p>}
    </>
  );
}
