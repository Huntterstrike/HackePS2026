import { localizedError } from '../../localizedCopy';
import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { request } from '../../api';
import { NATIVE } from '../../auth0';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';

// Dónde abre el cliente el informe al escanear el QR. En la APK el origen es https://localhost, que en
// otro móvil no lleva a ningún sitio: hace falta VITE_PUBLIC_URL (p. ej. http://<IP-del-PC>:5173) o no hay QR.
const PUBLIC_BASE = import.meta.env.VITE_PUBLIC_URL || (NATIVE ? null : window.location.origin);

export default function ConfirmedStep({ inspectionId, reportUrl, initialDelivery }) {
  const { t } = useT();
  const [qr, setQr] = useState();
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
  useEffect(() => {
    if (!PUBLIC_BASE) return;
    let ignore = false;
    QRCode.toDataURL(new URL(reportUrl, PUBLIC_BASE).href, { width: 480, margin: 1 })
      .then((url) => { if (!ignore) setQr(url); }, () => {});
    return () => { ignore = true; };
  }, [reportUrl]);
  return (
    <section className="panel">
      <h2>{t('confirmed')}</h2>
      <p>{t('confirmed_hint')}</p>
      {qr && (
        <figure className="report-qr">
          <img src={qr} alt={t('report_qr')} />
          <figcaption className="hint">{t('scan_report')}</figcaption>
        </figure>
      )}
      <button type="button" className="secondary" aria-live="polite" disabled={busy || sending || sent} onClick={sendEmail}>
        {t(sending || busy ? 'report_email_sending' : sent ? 'report_email_sent' : failed ? 'report_email_retry' : 'report_email_send')}
      </button>
      {(error || failed) && !busy && !sending && <p className="feedback error" role="alert">
        {error ? localizedError(error, t) : t(delivery?.error === 'no_customer_contact' ? 'report_email_missing' : 'report_email_failed')}
      </p>}
      <BottomBar>
        <a className="button secondary" href="/">{t('back_home')}</a>
        <a className="button" href={reportUrl}>{t('open_report')}</a>
      </BottomBar>
    </section>
  );
}
