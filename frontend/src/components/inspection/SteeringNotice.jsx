import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import CarMap from './CarMap';
import { guideMode, setGuideMode } from '../../voice';

// Aviso antes de las fotos: con el volante girado se ve la banda de rodadura de las ruedas delanteras.
// chooseGuide (revisión semi-manual): se empieza con guía por voz (manos libres) o manual; la última va primero.
export default function SteeringNotice({ onContinue, chooseGuide = false }) {
  const { t } = useT();
  const last = guideMode();
  const start = (mode) => { setGuideMode(mode); onContinue(); };
  const buttons = ['voice', 'manual'].sort((a) => (a === last ? -1 : 1));
  return (
    <section className="panel notice" role="alertdialog" aria-labelledby="steering-title" aria-describedby="steering-text">
      <div className="steering-art" aria-hidden="true">
        <CarMap className="steering-car" active={['di', 'dd']} steer={-24} arrows />
        <svg className="steering-wheel" viewBox="0 0 100 100">
          <path className="steer-arrow" d="M22 18 Q50 0 78 18" markerEnd="url(#car-arrow)" transform="scale(-1 1) translate(-100 0)" />
          <g transform="rotate(-30 50 56)">
            <circle cx="50" cy="56" r="30" className="rim" />
            <circle cx="50" cy="56" r="8" className="hub" />
            <path d="M42 56 H20 M58 56 H80 M50 64 V86" className="spoke" />
          </g>
        </svg>
      </div>
      <h2 id="steering-title">{t('steering_title')}</h2>
      <p id="steering-text">{t('steering_text')}</p>
      {chooseGuide && <p className="hint">{t('guide_choice_hint')}</p>}
      <BottomBar>
        {chooseGuide ? buttons.map((mode, index) => (
          <button key={mode} className={index ? 'secondary' : undefined} autoFocus={!index} onClick={() => start(mode)}>
            {t('guide_start_' + mode)}
          </button>
        )) : <button onClick={onContinue} autoFocus>{t('steering_ok')}</button>}
      </BottomBar>
    </section>
  );
}
