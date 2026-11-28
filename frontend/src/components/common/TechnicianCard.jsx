import { useEffect, useRef } from 'react';
import { useT } from '../../i18n';
import Avatar from './Avatar';

// Tarjeta técnica: la credencial del técnico identificado, en un <dialog> nativo (Escape la cierra).
export default function TechnicianCard({ technician, onClose, logout }) {
  const { t, lang } = useT();
  const dialog = useRef(null);
  useEffect(() => { dialog.current.showModal(); }, []);

  const rows = [
    ['card_id', technician.id],
    ['card_workshop', technician.workshop],
    ['card_email', technician.email],
    ['card_nfc', technician.nfc_uid ? '✓ ' + t('card_nfc_linked') + ' · ••' + technician.nfc_uid.slice(-6) : t('card_nfc_pin')],
    ['card_since', new Date(technician.since).toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' })],
  ].filter(([, value]) => value);

  return (
    <dialog ref={dialog} className="tech-card" aria-labelledby="tech-card-name" onClose={onClose}
      onClick={(event) => event.target === dialog.current && dialog.current.close()}>
      <div className="tech-card-band">
        <span className="wordmark">Rodi<span>Vision</span></span>
        <span>{t('card_title')}</span>
        <button className="icon" aria-label={t('close')} onClick={() => dialog.current.close()}>✕</button>
      </div>
      <div className="tech-card-body">
        <Avatar technician={technician} size="large" />
        <h2 id="tech-card-name">{technician.name}</h2>
        <span className="role-chip">{t('role_' + technician.role)}</span>
        <dl>
          {rows.map(([label, value]) => (
            <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>
          ))}
        </dl>
        <button className="secondary wide" onClick={logout}>{t('logout')}</button>
      </div>
    </dialog>
  );
}
