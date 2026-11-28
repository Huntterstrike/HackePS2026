import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import TyreLoader from '../common/TyreLoader';
import Capture from './Capture';

// Paso del vídeo 360°. Solo deja avanzar cuando el backend marca la inspección como lista.
export default function VideoStep({ slot, ready, upload, back, next }) {
  const { t } = useT();
  return (
    <section className="panel">
      <h2>{t('video')}</h2>
      <p className="hint">{t('video_hint')}</p>
      <div className="captures">
        <Capture label={t('video')} type="video" slot={slot} onFile={(file) => upload('video', '/video', file)} />
      </div>
      {slot && !ready && slot.state !== 'error' && <TyreLoader label={t('analysing_video')} />}
      {ready && <p className="ready-note" role="status">✓ {t('all_ready')}</p>}
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!ready} onClick={next}>{t('review_cta')}</button>
      </BottomBar>
    </section>
  );
}
