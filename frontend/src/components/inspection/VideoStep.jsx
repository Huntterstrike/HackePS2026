import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import TyreLoader from '../common/TyreLoader';
import Capture from './Capture';
import WalkaroundGuide from './WalkaroundGuide';

// analysing: el vídeo está subido y se analiza; ya se puede pasar a revisar las ruedas.
export default function VideoStep({ slot, failed, canReview, analysing, ready, upload, back, next }) {
  const { t } = useT();
  return (
    <section className="panel">
      <h2>{t('video')}</h2>
      <p className="hint">{t('video_hint')}</p>
      {!slot && <WalkaroundGuide />}
      {import.meta.env.MODE !== 'mock' && <p className="hint">{t('video_gemini_notice')}</p>}
      <div className="captures">
        <Capture label={t('video')} type="video" slot={slot} onFile={(file) => upload('video', '/video', file)} />
      </div>
      {failed && <p role="alert" className="feedback error">{t('video_failed')}</p>}
      {analysing && <TyreLoader label={t('analysing_video')} />}
      {analysing && <p className="hint" role="status">{t('review_while_analysing')}</p>}
      {canReview && !analysing && !failed && <p className="ready-note" role="status">✓ {t(ready ? 'all_ready' : 'video_ready')}</p>}
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!canReview} onClick={next}>{t('review_cta')}</button>
      </BottomBar>
    </section>
  );
}
