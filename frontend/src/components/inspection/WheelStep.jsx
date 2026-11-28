import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import Capture from './Capture';
import CarMap from './CarMap';

// Paso de una rueda: una foto que el backend analiza en segundo plano, así que se puede avanzar enseguida.
export default function WheelStep({ code, slot, upload, back, next }) {
  const { t } = useT();
  const ready = ['uploading', 'done'].includes(slot?.state);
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
        <Capture label={t('photo')} type="image" slot={slot}
          onFile={(file) => upload('tyre-' + code, '/tyres/' + code, file)} />
      </div>
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!ready} onClick={next}>{t('next')}</button>
      </BottomBar>
    </section>
  );
}
