import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';

export default function ConfirmedStep({ reportUrl }) {
  const { t } = useT();
  return (
    <section className="panel">
      <h2>{t('confirmed')}</h2>
      <p>{t('confirmed_hint')}</p>
      <BottomBar>
        <a className="button secondary" href="/">{t('new_inspection')}</a>
        <a className="button" href={reportUrl}>{t('open_report')}</a>
      </BottomBar>
    </section>
  );
}
