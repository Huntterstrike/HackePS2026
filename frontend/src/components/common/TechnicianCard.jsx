import { useEffect, useRef } from 'react';
import { useT } from '../../i18n';
import Avatar from './Avatar';

// Tarjeta técnica: la credencial del técnico identificado, en un <dialog> nativo (Escape o tocar fuera la cierran).
export default function TechnicianCard({ technician, onClose, logout }) {
  const { t, lang } = useT();
  const dialog = useRef(null);
  useEffect(() => { dialog.current.showModal(); }, []);
  const close = () => dialog.current.close();
  const since = technician.since && new Date(technician.since).toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' });

  return (
    <dialog ref={dialog} className="tech-card" aria-labelledby="tech-card-name" onClose={onClose}
      onClick={(event) => event.target === dialog.current && close()}>
      <div className="badge">
        <span className="badge-slot" aria-hidden="true" />
        <button className="badge-close" aria-label={t('close')} onClick={close}>✕</button>
        <header className="badge-band">
          <span className="wordmark">Rodi<span>Vision</span></span>
          <span className="badge-kind">{t('card_title')}</span>
        </header>
        <div className="badge-body">
          <Avatar technician={technician} size="large" />
          <h2 id="tech-card-name">{technician.name}</h2>
          {technician.username && <p className="badge-user">@{technician.username}</p>}
          <span className="role-chip">{t('role_' + technician.role)}</span>
          <dl>
            {technician.workshop && <div><dt>{t('card_workshop')}</dt><dd>{technician.workshop}</dd></div>}
            {since && <div><dt>{t('card_since')}</dt><dd>{since}</dd></div>}
          </dl>
          {technician.employee_id && (
            <div className="badge-id">
              <span className="barcode" aria-hidden="true" />
              <span><small>{t('card_id')}</small> {technician.employee_id}</span>
            </div>
          )}
        </div>
        <footer className="badge-foot">
          <button className="secondary wide" onClick={logout}>{t('logout')}</button>
        </footer>
      </div>
    </dialog>
  );
}
