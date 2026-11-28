import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';

// Aviso antes de las fotos: con el volante girado se ve la banda de rodadura de las ruedas delanteras.
export default function SteeringNotice({ onContinue }) {
  const { t } = useT();
  return (
    <section className="panel notice" role="alertdialog" aria-labelledby="steering-title" aria-describedby="steering-text">
      <svg className="steering-art" viewBox="0 0 120 150" aria-hidden="true">
        <rect x="30" y="10" width="60" height="130" rx="22" className="car" />
        {/* Ruedas delanteras giradas y traseras rectas */}
        <rect x="14" y="26" width="12" height="26" rx="3" className="wheel active" transform="rotate(-25 20 39)" />
        <rect x="94" y="26" width="12" height="26" rx="3" className="wheel active" transform="rotate(-25 100 39)" />
        <rect x="14" y="98" width="12" height="26" rx="3" className="wheel" />
        <rect x="94" y="98" width="12" height="26" rx="3" className="wheel" />
        <path d="M78 66 a22 22 0 1 0 -36 0" className="arrow" />
        <path d="M36 58 l6 8 l7 -7" className="arrow" />
      </svg>
      <h2 id="steering-title">{t('steering_title')}</h2>
      <p id="steering-text">{t('steering_text')}</p>
      <BottomBar><button onClick={onContinue} autoFocus>{t('steering_ok')}</button></BottomBar>
    </section>
  );
}
