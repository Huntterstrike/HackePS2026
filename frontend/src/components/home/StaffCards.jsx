import { useEffect, useState } from 'react';
import { request } from '../../api';
import { useT } from '../../i18n';
import { localizedError } from '../../localizedCopy';
import Avatar from '../common/Avatar';
import NfcTap from '../login/NfcTap';
import RegisterForm from '../login/RegisterForm';

// Equipo del centro (solo recepción): alta de técnicos y sus tarjetas NFC. Va debajo de las entradas de hoy,
// que es lo que recepción mira todo el día.
export default function StaffCards() {
  const { t } = useT();
  const [staff, setStaff] = useState(null);
  const [registering, setRegistering] = useState(false);
  const [linking, setLinking] = useState(null); // id de quien está pasando la tarjeta
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState('');

  const load = () => request('/technicians/staff').then(setStaff, setError);
  useEffect(() => { load(); }, []);

  // Alta o tarjeta: al terminar, mensaje y lista recargada.
  async function act(action) {
    setBusy(true);
    setError(null);
    try {
      setDone(await action());
      setLinking(null);
      setRegistering(false);
      await load();
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }
  const register = (body) => act(async () => {
    const { technician: created } = await request('/technicians', { method: 'POST', body });
    return t('technician_created', { name: created.name, workshop: created.workshop });
  });
  const link = (person, uid) => act(async () => {
    await request('/technicians/' + encodeURIComponent(person.id) + '/card', { method: 'PUT', body: { nfc_uid: uid } });
    return t('card_linked', { name: person.name });
  });
  const reset = () => { setDone(''); setError(null); };

  return (
    <section className="panel team">
      <div className="team-head">
        <h2>{t('team')}{staff && <span className="count"> · {staff.length}</span>}</h2>
        {!registering && (
          <button type="button" className="secondary team-add" onClick={() => { reset(); setLinking(null); setRegistering(true); }}>
            + {t('team_add')}
          </button>
        )}
      </div>
      {done && <p className="feedback ok" role="status">{done}</p>}
      {error && <p className="feedback error" role="alert">{localizedError(error, t)}</p>}
      {registering && <RegisterForm busy={busy} onRegister={register} onCancel={() => { reset(); setRegistering(false); }} />}
      {!staff ? !error && <span className="skeleton skeleton-row" role="status" aria-label={t('staff_loading')} /> : (
        <ul className="inspection-list staff-list">
          {staff.map((person) => (
            <li key={person.id}>
              <div className="staff-row">
                <Avatar technician={person} />
                <span className="staff-name">
                  <strong>{person.name}</strong>
                  <small>
                    {t('role_' + person.role)} · <span className={person.has_card ? 'card-ok' : 'card-missing'}>
                      {t(person.has_card ? 'has_card' : 'no_card')}</span>
                  </small>
                </span>
                {linking !== person.id && (
                  <button type="button" className={'card-button' + (person.has_card ? '' : ' missing')} disabled={busy}
                    onClick={() => { reset(); setRegistering(false); setLinking(person.id); }}>
                    {t(person.has_card ? 'change_card' : 'link_card')}
                  </button>
                )}
              </div>
              {linking === person.id && (
                <div className="staff-link">
                  <p className="hint">{t('card_tap_for', { name: person.name })}{person.has_card && ' ' + t('card_replaces')}</p>
                  <NfcTap busy={busy} onUid={(uid) => link(person, uid)} unsupported="nfc_unsupported_link" />
                  <button type="button" className="link" onClick={() => setLinking(null)}>{t('register_cancel')}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
