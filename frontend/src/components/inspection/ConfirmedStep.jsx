import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { NATIVE } from '../../auth0';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import { LIMIT_MS, elapsed, formatDuration, readTimer } from '../../stopwatch';
import EmailReport from '../common/EmailReport';

// Dónde abre el cliente el informe al escanear el QR. En la APK el origen es https://localhost, que en
// otro móvil no lleva a ningún sitio: hace falta VITE_PUBLIC_URL (p. ej. http://<IP-del-PC>:5173) o no hay QR.
const PUBLIC_BASE = import.meta.env.VITE_PUBLIC_URL || (NATIVE ? null : window.location.origin);

export default function ConfirmedStep({ inspectionId, reportUrl, initialDelivery }) {
  const { t } = useT();
  const timer = readTimer(inspectionId); // cronómetro de la inspección (stopwatch.js)
  const took = elapsed(timer);
  const [qr, setQr] = useState();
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
      {timer?.end && (
        <p className={'duration ' + (took <= LIMIT_MS ? 'ok' : 'over')}>
          <strong>{t('inspection_took', { time: formatDuration(took) })}</strong>
          <span>{t(took <= LIMIT_MS ? 'under_limit' : 'over_limit')}</span>
        </p>
      )}
      {qr && (
        <figure className="report-qr">
          <img src={qr} alt={t('report_qr')} />
          <figcaption className="hint">{t('scan_report')}</figcaption>
        </figure>
      )}
      <EmailReport inspectionId={inspectionId} initialDelivery={initialDelivery} />
      <BottomBar>
        <a className="button secondary" href="/">{t('back_home')}</a>
        <a className="button" href={reportUrl}>{t('open_report')}</a>
      </BottomBar>
    </section>
  );
}
