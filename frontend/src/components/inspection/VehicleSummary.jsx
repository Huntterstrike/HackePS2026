import { useT } from '../../i18n';

// Lo que sabemos del coche por la base de datos de clientes: marca, modelo y última visita.
export default function VehicleSummary({ vehicle, history }) {
  const { t, lang } = useT();
  const last = history?.at(-1);
  return (
    <div className="vehicle-summary">
      <span className="plate-badge">{vehicle.plate}</span>
      <div>
        <strong>{vehicle.make ? vehicle.make + ' ' + vehicle.model : t('unknown_vehicle')}</strong>
        <p className="hint">{last
          ? t('last_visit', { date: new Date(last.date).toLocaleDateString(lang), summary: last.summary })
          : t('no_history')}</p>
      </div>
    </div>
  );
}
