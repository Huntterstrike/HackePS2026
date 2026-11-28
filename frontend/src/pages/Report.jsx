import { localizedError, reportRecommendation } from '../localizedCopy';
import { useEffect, useState } from 'react';
import { request } from '../api';
import { useT } from '../i18n';
import BottomBar from '../components/common/BottomBar';
import CarMap from '../components/inspection/CarMap';
import EmailReport from '../components/common/EmailReport';
import DamageList from '../components/report/DamageList';
import TyreList from '../components/report/TyreList';

const BOOKING_URL = 'https://www.rodi.es/cita-previa/';

// Informe público para el cliente (/r/{token}). home: lo abre un técnico con sesión, que puede volver al inicio.
export default function Report({ token, home }) {
  const { t } = useT();
  const [state, setState] = useState({});
  useEffect(() => {
    let ignore = false;
    request('/reports/' + encodeURIComponent(token)).then(
      (report) => { if (!ignore) setState({ report }); },
      (error) => { if (!ignore) setState({ error }); },
    );
    return () => { ignore = true; };
  }, [token]);

  const { report, error } = state;
  return (
    <>
      <div className="intro">
        <h1>{t('report')}</h1>
        {report && <p>{report.vehicle.make} {report.vehicle.model}</p>}
        {report?.technician && <p className="hint">{t('inspected_by', { name: report.technician.name })}</p>}
      </div>
      {error ? <p role="alert" className="feedback error">{localizedError(error, t)}</p> :
        !report ? (
          <section className="panel" role="status" aria-label={t('loading')}>
            <span className="skeleton skeleton-summary" />
            <div className="wheel-grid">{[1, 2, 3, 4].map((key) => <span key={key} className="skeleton skeleton-tile" />)}</div>
          </section>
        ) : (
          <section className="panel">
            {report.summary && (
              <div className="report-summary">
                <CarMap status={Object.fromEntries(report.tyres.map((tyre) => [tyre.code, tyre.depth?.status ?? 'unknown']))} />
                <div>
                  <p className="intro-kicker">{t('recommendation')}</p>
                  <p className={'headline ' + report.summary.worst_tyre_status}>{reportRecommendation(report.tyres, t)}</p>
                  <a className="button" href={BOOKING_URL} target="_blank" rel="noopener noreferrer">{t('book_appointment')}</a>
                </div>
              </div>
            )}
            <TyreList tyres={report.tyres} />
            {report.video_analysis_status === 'failed'
              ? <p className="hint">{t('video_failed_review')}</p>
              : <DamageList damages={report.damages} vehicle={report.vehicle} />}
            {/* Solo el técnico con sesión: enviar el informe al correo del cliente, al final del resumen. */}
            {home && report.inspection_id && (
              <div className="report-send">
                <h2>{t('report_send_title')}</h2>
                <EmailReport inspectionId={report.inspection_id} />
              </div>
            )}
          </section>
        )}
      {home && <BottomBar><a className="button secondary" href="/">{t('back_home')}</a></BottomBar>}
    </>
  );
}
