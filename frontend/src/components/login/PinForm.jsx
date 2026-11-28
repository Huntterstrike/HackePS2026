import { useT } from '../../i18n';

// Plan B cuando el móvil no tiene NFC o la tarjeta no se lee.
export default function PinForm({ onPin, busy }) {
  const { t } = useT();
  return (
    <form className="pin" onSubmit={(event) => {
      event.preventDefault();
      onPin(new FormData(event.currentTarget).get('pin'));
    }}>
      <label>{t('pin')}
        <input name="pin" type="password" inputMode="numeric" pattern="[0-9]{4,8}" autoComplete="off" required />
      </label>
      <button className="secondary" disabled={busy}>{t('pin_submit')}</button>
    </form>
  );
}
