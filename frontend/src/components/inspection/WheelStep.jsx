import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import Capture from './Capture';
import CarMap from './CarMap';

// Dos fotos por rueda: flanco (la rueda entera de frente) y banda (la banda de rodadura).
const views = ['sidewall', 'tread'];

// Paso de una rueda. El backend analiza en segundo plano, así que se puede avanzar en cuanto se eligen las dos fotos.
export default function WheelStep({ code, slots, upload, back, next }) {
  const { t } = useT();
  const key = (view) => 'tyre-' + code + '-' + view;
  const ready = views.every((view) => ['uploading', 'done'].includes(slots[key(view)]?.state));
  return (
    <section className="panel">
      <div className="wheel-head">
        <CarMap active={code} />
        <div>
          <h2><span className="wheel-code">{code}</span> {t(code)}</h2>
          <p className="hint">{t('wheel_hint')}</p>
        </div>
      </div>
      <div className="captures">
        {views.map((view) => (
          <Capture key={view} label={t('photo_' + view)} type="image" guide={view} slot={slots[key(view)]}
            onFile={(file) => upload(key(view), '/tyres/' + code + '/' + view, file)} />
        ))}
      </div>
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!ready} onClick={next}>{t('next')}</button>
      </BottomBar>
    </section>
  );
}
