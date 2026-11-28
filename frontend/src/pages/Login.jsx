import { localizedError } from '../localizedCopy';
import { useState } from 'react';
import { request } from '../api';
import { login, logout, signup } from '../auth0';
import { useT } from '../i18n';
import NfcTap from '../components/login/NfcTap';
import PinForm from '../components/login/PinForm';
import RegisterForm from '../components/login/RegisterForm';
import WorkshopPicker from '../components/login/WorkshopPicker';

// Inicio de sesión en dos pasos: Auth0 autentica al técnico y su tarjeta NFC (o el PIN)
// demuestra que está delante del coche. Sin Auth0 configurado, solo el segundo paso.
export default function Login({ auth, onLogin }) {
  const { t } = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [registering, setRegistering] = useState(false);

  async function identify(path, body) {
    setBusy(true);
    setError('');
    try {
      const { technician } = await request(path, { method: 'POST', body });
      onLogin({ ...technician, nfc_uid: body.uid ?? body.nfc_uid }); // nfc_uid vacío si entró con PIN
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  if (auth && !auth.isAuthenticated) {
    return (
      <>
        <div className="intro">
          <h1>{t('workshop_title')}</h1>
          <p>{t('auth0_subtitle')}</p>
        </div>
        {auth.error && <p className="feedback error" role="alert">{localizedError(auth.error, t, 'error_login')}</p>}
        <section className="panel">
          <p className="step-label">{t('login_step', { n: 1 })}</p>
          <button className="wide" onClick={() => login(auth)}>{t('auth0_button')}</button>
          <button className="wide secondary signup" onClick={() => signup(auth)}>{t('auth0_signup')}</button>
        </section>
      </>
    );
  }

  return (
    <>
      <div className="intro">
        <h1>{t('login_title')}</h1>
        <p>{t('login_subtitle')}</p>
        {auth && <p className="hint workshop-device">{t('workshop_device', { name: auth.user.name })}</p>}
      </div>
      {error && <p className="feedback error" role="alert">{localizedError(error, t)}</p>}
      <section className="panel">
        {auth && <p className="step-label">{t('login_step', { n: 2 })}</p>}
        <WorkshopPicker />
        {registering ? (
          <RegisterForm busy={busy} onCancel={() => { setRegistering(false); setError(''); }}
            onRegister={(body) => identify('/technicians', body)} />
        ) : (
          <>
            <NfcTap busy={busy} onUid={(uid) => identify('/auth/nfc', { uid })} />
            <p className="divider"><span>{t('or')}</span></p>
            <PinForm busy={busy} onPin={(pin) => identify('/auth/pin', { pin })} />
            <button className="link other-user" onClick={() => { setRegistering(true); setError(''); }}>{t('new_technician')}</button>
          </>
        )}
        {auth && <button className="link other-user" onClick={() => logout(auth)}>
          {t('not_you')}</button>}
      </section>
    </>
  );
}
