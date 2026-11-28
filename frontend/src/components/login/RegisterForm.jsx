import { useState } from 'react';
import { useT } from '../../i18n';
import NfcTap from './NfcTap';

// Alta de un técnico nuevo: nombre, PIN y, si tiene tarjeta, su número de serie para entrar con NFC.
export default function RegisterForm({ defaultName, busy, onRegister, onCancel }) {
  const { t } = useT();
  const [uid, setUid] = useState('');
  return (
    <form className="register" onSubmit={(event) => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      onRegister({ name: data.get('name').trim(), pin: data.get('pin'), ...(uid && { nfc_uid: uid }) });
    }}>
      <h2>{t('register_title')}</h2>
      <p className="hint">{t('register_hint')}</p>
      <label>{t('register_name')}
        <input name="name" defaultValue={defaultName} autoComplete="name" maxLength={60} pattern=".*\S.*" required />
      </label>
      <label>{t('register_pin')}
        <input name="pin" type="password" inputMode="numeric" pattern="[0-9]{4,8}" autoComplete="new-password" required />
      </label>
      <p className="register-card">{t('register_card')}</p>
      {uid ? <p className="ready-note" role="status">✓ {t('register_card_linked')}</p> : <NfcTap busy={busy} onUid={setUid} />}
      <button className="wide" disabled={busy}>{t('register_submit')}</button>
      <button type="button" className="link other-user" onClick={onCancel}>{t('register_cancel')}</button>
    </form>
  );
}
