import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';

// Solo la matrícula: marca, modelo e histórico salen de la base de datos de clientes.
export default function VehicleForm({ create, busy }) {
  const { t } = useT();
  function submit(event) {
    event.preventDefault();
    const plate = new FormData(event.currentTarget).get('plate').toUpperCase().replace(/[\s-]/g, '');
    create({ plate });
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2>{t('vehicle')}</h2>
      <div className="fields">
        <label>{t('plate')}
          {/* Con forma de matrícula española: franja azul de la UE con sus estrellas y la «E» */}
          <span className="plate-field">
            <span className="plate-eu" aria-hidden="true">
              <svg viewBox="0 0 20 20">
                {Array.from({ length: 12 }, (_, index) => (
                  <circle key={index} cx={10 + 7 * Math.cos((index * Math.PI) / 6)} cy={10 + 7 * Math.sin((index * Math.PI) / 6)} r="1.3" />
                ))}
              </svg>
              E
            </span>
            <input name="plate" className="plate" placeholder="1234 ABC" maxLength={20}
              autoCapitalize="characters" autoComplete="off" pattern=".*\S.*" required />
          </span>
        </label>
      </div>
      <p className="hint">{t('vehicle_hint')}</p>
      <BottomBar><button disabled={busy}>{busy ? t('creating') : t('create')}</button></BottomBar>
    </form>
  );
}
