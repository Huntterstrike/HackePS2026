import { useT } from '../../i18n';

// Daños de carrocería que el mecánico confirmó.
export default function DamageList({ damages }) {
  const { t } = useT();
  return (
    <>
      <h2 className="report-damages">{t('body')}</h2>
      {damages.length > 0 ? (
        <ul>{damages.map((damage) => <li key={damage.part}>{damage.description}</li>)}</ul>
      ) : <p>{t('no_confirmed')}</p>}
    </>
  );
}
