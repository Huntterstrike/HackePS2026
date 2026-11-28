import { useT } from '../../i18n';
import PlateBadge from '../common/PlateBadge';

// Lo que sabemos del coche por la base de datos de clientes: marca, modelo y última visita.
export default function VehicleSummary({ vehicle, history, country }) {
  const { t, lang } = useT();
  const last = history?.at(-1);
  return (
    <div className="vehicle-summary">
      <PlateBadge plate={vehicle.plate} country={vehicle.country ?? country} />
      <div>
        <strong>{vehicle.make ? [vehicle.make, vehicle.model].filter(Boolean).join(' ') : t('unknown_vehicle')}</strong>
        {(vehicle.color || vehicle.year) && (
          <small className="vehicle-extra">{[vehicle.color && t('color_' + vehicle.color), vehicle.year].filter(Boolean).join(' · ')}</small>
        )}
        <p className="hint">{last
          ? t('last_visit', { date: new Date(last.date).toLocaleDateString(lang), summary: last.summary })
          : t('no_history')}</p>
      </div>
    </div>
  );
}
