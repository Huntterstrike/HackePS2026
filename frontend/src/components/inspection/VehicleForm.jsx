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
          <input name="plate" className="plate" placeholder="1234 ABC" maxLength={20}
            autoCapitalize="characters" autoComplete="off" pattern=".*\S.*" required />
        </label>
      </div>
      <p className="hint">{t('vehicle_hint')}</p>
      <BottomBar><button disabled={busy}>{busy ? t('creating') : t('create')}</button></BottomBar>
    </form>
  );
}
