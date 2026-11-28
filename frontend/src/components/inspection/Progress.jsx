import { useT } from '../../i18n';

export default function Progress({ step, total }) {
  const { t } = useT();
  return (
    <div className="progress">
      <span>{t('step', { n: step + 1, total })}</span>
      <div className="bar"><div style={{ width: ((step + 1) / total) * 100 + '%' }} /></div>
    </div>
  );
}
