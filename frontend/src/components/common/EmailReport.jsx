import { useEffect, useState } from 'react';
import { request } from '../../api';
import { useT } from '../../i18n';
import { localizedError } from '../../localizedCopy';

// Botón para enviar el informe al correo del cliente (n8n) y su estado. Lo usan la pantalla de confirmada y el
// informe interactivo. Sin initialDelivery, consulta el estado del envío al montarse.
export default function EmailReport({ inspectionId, initialDelivery }) {
  const { t } = useT();
  const [delivery, setDelivery] = useState(initialDelivery);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const endpoint = '/inspections/' + encodeURIComponent(inspectionId) + '/email';
  const sending = delivery?.status === 'sending';
  const email = delivery?.channels?.email;
  const sent = email?.status === 'sent' || (!email && delivery?.status === 'sent' && delivery.channel?.split(',').includes('email'));
  const failed = email?.status === 'failed' || delivery?.status === 'send_failed';

  async function sendEmail() {
    setBusy(true);
    setError('');
    try {
      setDelivery((await request(endpoint, { method: 'POST' })).delivery);
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (initialDelivery !== undefined) return;
    let ignore = false;
    request(endpoint).then((result) => { if (!ignore) setDelivery(result.delivery); }, () => {});
    return () => { ignore = true; };
  }, [endpoint]);

  useEffect(() => {
    if (!sending) return;
    let stopped = false;
    let pending = false;
    const refresh = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const result = await request(endpoint);
        if (!stopped) setDelivery(result.delivery);
      } catch {
        // A previous send remains in progress while the connection recovers.
      } finally {
        pending = false;
      }
    };
    const timer = setInterval(refresh, 2500);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [endpoint, sending]);

  return (
    <div className="email-report">
      <button type="button" className="secondary" aria-live="polite" disabled={busy || sending || sent} onClick={sendEmail}>
        {t(sending || busy ? 'report_email_sending' : sent ? 'report_email_sent' : failed ? 'report_email_retry' : 'report_email_send')}
      </button>
      {(error || failed) && !busy && !sending && <p className="feedback error" role="alert">
        {error ? localizedError(error, t) : t(delivery?.error === 'no_customer_contact' ? 'report_email_missing' : 'report_email_failed')}
      </p>}
    </div>
  );
}
