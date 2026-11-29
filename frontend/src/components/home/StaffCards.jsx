import { useState } from 'react';
import { request } from '../../api';
import { useT } from '../../i18n';
import { localizedError } from '../../localizedCopy';
import Avatar from '../common/Avatar';
import NfcTap from '../login/NfcTap';

// Recepción vincula o cambia la tarjeta NFC de la gente de su centro. Plegado: se carga al abrirlo.
export default function StaffCards() {
  const { t } = useT();
  const [staff, setStaff] = useState(null);
  const [linking, setLinking] = useState(null); // id de quien está pasando la tarjeta
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState('');

  async function link(person, uid) {
    setBusy(true);
    setError(null);
    try {
      const updated = await request('/technicians/' + encodeURIComponent(person.id) + '/card', { method: 'PUT', body: { nfc_uid: uid } });
      setStaff((list) => list.map((item) => (item.id === updated.id ? updated : item)));
      setDone(t('card_linked', { name: person.name }));
      setLinking(null);
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="panel staff-cards" onToggle={(event) => {
      if (event.currentTarget.open && !staff) request('/technicians/staff').then(setStaff, setError);
    }}>
      <summary><h2>{t('staff_cards')}</h2></summary>
      <p className="hint">{t('staff_cards_hint')}</p>
      {done && <p className="feedback ok" role="status">{done}</p>}
      {error && <p className="feedback error" role="alert">{localizedError(error, t)}</p>}
      {!staff ? !error && <p className="hint">{t('staff_loading')}</p> : (
        <ul className="staff-list">
          {staff.map((person) => (
            <li key={person.id}>
              <div className="staff-row">
                <Avatar technician={person} />
                <span className="staff-name">
                  <strong>{person.name}</strong>
                  <small>{t(person.role === 'recepcion' ? 'role_reception' : 'role_mechanic')}</small>
                </span>
                <span className={'status-chip ' + (person.has_card ? 'confirmed' : 'ready_for_review')}>
                  {t(person.has_card ? 'has_card' : 'no_card')}
                </span>
              </div>
              {linking === person.id ? (
                <div className="staff-link">
                  <p className="hint">{t('card_tap_for', { name: person.name })}</p>
                  <NfcTap busy={busy} onUid={(uid) => link(person, uid)} />
                  <button type="button" className="link" onClick={() => setLinking(null)}>{t('register_cancel')}</button>
                </div>
              ) : (
                <button type="button" className="secondary" disabled={busy}
                  onClick={() => { setDone(''); setError(null); setLinking(person.id); }}>
                  {t(person.has_card ? 'change_card' : 'link_card')}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
