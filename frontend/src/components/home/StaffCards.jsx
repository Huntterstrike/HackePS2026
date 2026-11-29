import { useEffect, useState } from 'react';
import { request } from '../../api';
import { useT } from '../../i18n';
import { localizedError } from '../../localizedCopy';
import Avatar from '../common/Avatar';
import NfcTap from '../login/NfcTap';
import RegisterForm from '../login/RegisterForm';
import { randomPin } from '../../pin';

// Equipo del centro (solo recepción): alta de técnicos, sus tarjetas NFC y un PIN nuevo si lo olvidan. Va debajo de las entradas de hoy,
// que es lo que recepción mira todo el día.
export default function StaffCards() {
  const { t } = useT();
  const [staff, setStaff] = useState(null);
  const [registering, setRegistering] = useState(false);
  const [open, setOpen] = useState(null); // {id, kind: 'card' | 'pin'}: acción abierta en una fila
  const [issued, setIssued] = useState(null); // {id, pin}: PIN nuevo, se enseña una sola vez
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
      setOpen(null);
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
  const newPin = (person) => act(async () => {
    const pin = randomPin();
    await request('/technicians/' + encodeURIComponent(person.id) + '/pin', { method: 'PUT', body: { pin } });
    setIssued({ id: person.id, pin });
    return '';
  });
  const reset = () => { setDone(''); setError(null); setIssued(null); };
  const show = (person, kind) => { reset(); setRegistering(false); setOpen({ id: person.id, kind }); };
  const isOpen = (person, kind) => open?.id === person.id && open.kind === kind;

  return (
    <section className="panel team">
      <div className="team-head">
        <h2>{t('team')}{staff && <span className="count"> · {staff.length}</span>}</h2>
        {!registering && (
          <button type="button" className="secondary team-add" onClick={() => { reset(); setOpen(null); setRegistering(true); }}>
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
                {open?.id !== person.id && (
                  <span className="staff-actions">
                    <button type="button" className={'card-button' + (person.has_card ? '' : ' missing')} disabled={busy}
                      aria-label={t(person.has_card ? 'change_card' : 'link_card') + ' · ' + person.name} onClick={() => show(person, 'card')}>
                      {t('card_short')}
                    </button>
                    <button type="button" className="card-button" disabled={busy}
                      aria-label={t('pin_new') + ' · ' + person.name} onClick={() => show(person, 'pin')}>
                      {t('pin_short')}
                    </button>
                  </span>
                )}
              </div>
              {isOpen(person, 'card') && (
                <div className="staff-link">
                  <p className="hint">{t('card_tap_for', { name: person.name })}{person.has_card && ' ' + t('card_replaces')}</p>
                  <NfcTap busy={busy} onUid={(uid) => link(person, uid)} unsupported="nfc_unsupported_link" />
                  <button type="button" className="link" onClick={() => setOpen(null)}>{t('register_cancel')}</button>
                </div>
              )}
              {isOpen(person, 'pin') && (
                <div className="staff-link">
                  <p className="hint">{t('pin_reset_hint', { name: person.name })}</p>
                  <button type="button" disabled={busy} onClick={() => newPin(person)}>{t('pin_new')}</button>
                  <button type="button" className="link" onClick={() => setOpen(null)}>{t('register_cancel')}</button>
                </div>
              )}
              {issued?.id === person.id && (
                <div className="pin-issued" role="status">
                  <span>{t('pin_new_for', { name: person.name })}</span>
                  <strong>{issued.pin}</strong>
                  <small>{t('pin_generated')}</small>
                  <button type="button" className="secondary" onClick={() => setIssued(null)}>{t('pin_done')}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
