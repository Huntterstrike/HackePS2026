import { useEffect, useRef } from 'react';
import { useT } from '../../i18n';

// Pregunta de sí o no con el estilo de la app, en un <dialog> nativo (Escape o tocar fuera = no).
export default function ConfirmDialog({ title, message, confirmLabel, onConfirm, onCancel }) {
  const { t } = useT();
  const dialog = useRef(null);
  useEffect(() => { dialog.current.showModal(); }, []);
  return (
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="confirm-title" onClose={onCancel}
      onClick={(event) => event.target === dialog.current && dialog.current.close()}>
      <h2 id="confirm-title">{title}</h2>
      <p>{message}</p>
      <div className="confirm-actions">
        <button type="button" className="secondary" autoFocus onClick={() => dialog.current.close()}>{t('confirm_review_first')}</button>
        <button type="button" onClick={onConfirm}>{confirmLabel}</button>
      </div>
    </dialog>
  );
}
