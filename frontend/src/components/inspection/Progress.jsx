import { useT } from '../../i18n';

// aside: algo a la derecha del «Paso X de 7» (el cronómetro).
export default function Progress({ step, total, aside }) {
  const { t } = useT();
  return (
    <div className="progress">
      <div className="progress-top"><span>{t('step', { n: step + 1, total })}</span>{aside}</div>
      <div className="bar"><div style={{ width: ((step + 1) / total) * 100 + '%' }} /></div>
    </div>
  );
}
