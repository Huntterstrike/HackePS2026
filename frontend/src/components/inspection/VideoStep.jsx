import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import TyreLoader from '../common/TyreLoader';
import Capture from './Capture';

export default function VideoStep({ slot, failed, canReview, ready, upload, back, next }) {
  const { t } = useT();
  return (
    <section className="panel">
      <h2>{t('video')}</h2>
      <p className="hint">{t('video_hint')}</p>
      <div className="captures">
        <Capture label={t('video')} type="video" slot={slot} onFile={(file) => upload('video', '/video', file)} />
      </div>
      {failed && <p role="alert" className="feedback error">{t('video_failed')}</p>}
      {slot && !canReview && slot.state !== 'error' && <TyreLoader label={t('analysing_video')} />}
      {ready && !failed && <p className="ready-note" role="status">✓ {t('all_ready')}</p>}
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!canReview} onClick={next}>{t('review_cta')}</button>
      </BottomBar>
    </section>
  );
}
