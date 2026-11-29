import { useState } from 'react';
import { useT } from '../../i18n';
import NfcTap from './NfcTap';
import { randomPin } from '../../pin';

// Alta de un técnico nuevo: nombre, PIN y, si tiene tarjeta, su número de serie para entrar con NFC.
export default function RegisterForm({ defaultName, busy, onRegister, onCancel }) {
  const { t } = useT();
  const [uid, setUid] = useState('');
  const [pin, setPin] = useState('');
  const [shown, setShown] = useState(false); // PIN generado: se ve para dictárselo al técnico
  return (
    <form className="register" onSubmit={(event) => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      onRegister({ name: data.get('name').trim(), pin, ...(uid && { nfc_uid: uid }) });
    }}>
      <h2>{t('register_title')}</h2>
      <p className="hint">{t('register_hint')}</p>
      <label>{t('register_name')}
        <input name="name" defaultValue={defaultName} autoComplete="name" maxLength={60} pattern=".*\S.*" required />
      </label>
      <label>{t('register_pin')}
        <span className="pin-field">
          <input name="pin" type={shown ? 'text' : 'password'} inputMode="numeric" pattern="[0-9]{4,8}" autoComplete="new-password"
            value={pin} onChange={(event) => { setPin(event.target.value); setShown(false); }} required />
          <button type="button" className="secondary" onClick={() => { setPin(randomPin()); setShown(true); }}>{t('pin_generate')}</button>
        </span>
      </label>
      {shown && <p className="hint" role="status">{t('pin_generated')}</p>}
      <p className="register-card">{t('register_card')}</p>
      {uid ? <p className="ready-note" role="status">✓ {t('register_card_linked')}</p> : <NfcTap busy={busy} onUid={setUid} unsupported="nfc_unsupported_link" />}
      <button className="wide" disabled={busy}>{t('register_submit')}</button>
      <button type="button" className="link other-user" onClick={onCancel}>{t('register_cancel')}</button>
    </form>
  );
}
