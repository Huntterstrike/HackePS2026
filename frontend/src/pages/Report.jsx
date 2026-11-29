import { localizedError, reportRecommendation } from '../localizedCopy';
import { useEffect, useState } from 'react';
import { apiUrl, request } from '../api';
import { useT } from '../i18n';
import BottomBar from '../components/common/BottomBar';
import EmailReport from '../components/common/EmailReport';
import PlateBadge from '../components/common/PlateBadge';
import DamageList from '../components/report/DamageList';
import TyreList from '../components/report/TyreList';
import WheelOverview from '../components/report/WheelOverview';

const STATUSES = ['ok', 'plan', 'replace', 'illegal'];
// En el mock no hay backend que genere el PDF.
const PDF_AVAILABLE = import.meta.env.MODE !== 'mock';

// Informe público para el cliente (/r/{token}). home: lo abre un técnico con sesión, que puede volver al inicio.
// Mismo orden que el correo del informe: el coche (matrícula y datos de la visita), el veredicto con qué hacer,
// las cuatro ruedas de un vistazo, el detalle de cada una, la carrocería y, al final, el PDF y a quién preguntar.
export default function Report({ token, home }) {
  const { t, lang } = useT();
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
  const vehicle = report?.vehicle ?? {};
  const car = [vehicle.make, vehicle.model].filter(Boolean).join(' ');
  const date = report?.date
    ? new Date(report.date + 'T12:00:00').toLocaleDateString(lang, { day: 'numeric', month: 'short', year: 'numeric' }) : null;
  const meta = [
    [t('report_date'), date],
    [t('report_km'), report?.odometer_km != null ? new Intl.NumberFormat(lang).format(report.odometer_km) + ' km' : null],
    [t('report_order'), report?.order_number],
    [t('report_centre'), report?.centre],
  ].filter(([, value]) => value);
  const worst = STATUSES.includes(report?.summary?.worst_tyre_status) ? report.summary.worst_tyre_status : 'unknown';
  // Preferencia de cambio del cliente: el backend manda la frase en castellano; con los datos se traduce aquí.
  const threshold = report?.summary?.customer_threshold;
  let notice = threshold?.message;
  if (typeof threshold?.threshold_mm === 'number') {
    const mm = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }).format(threshold.threshold_mm);
    const wheels = (threshold.tyres ?? []).map((code) => t(code).toLocaleLowerCase(lang));
    notice = wheels.length
      ? t('report_threshold', { mm, tyres: new Intl.ListFormat(lang, { type: 'conjunction' }).format(wheels) })
      : t('report_threshold_none', { mm });
  }

  return (
    <>
      <div className="intro">
        <h1>{t('report')}</h1>
        {report && (
          <div className="report-vehicle">
            {report.plate && <PlateBadge plate={report.plate} country={report.country} />}
            {car && <p>{car}{vehicle.year ? ` (${vehicle.year})` : ''}</p>}
          </div>
        )}
        {meta.length > 0 && (
          <dl className="report-meta">
            {meta.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
          </dl>
        )}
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
              <div className={'report-verdict ' + worst}>
                <p className="intro-kicker">{t('recommendation')}</p>
                <p className={'headline ' + worst}>{reportRecommendation(report.tyres, t)}</p>
                <p className="report-next">{t('report_next_' + worst)}</p>
                {notice && <p className="report-notice">{notice}</p>}
              </div>
            )}
            <WheelOverview tyres={report.tyres} />
            <TyreList tyres={report.tyres} />
            {report.video_analysis_status === 'failed'
              ? <p className="hint">{t('video_failed_review')}</p>
              : <DamageList damages={report.damages} vehicle={report.vehicle} />}
            <div className="report-actions">
              {PDF_AVAILABLE && (
                <a className="button secondary" href={apiUrl('/reports/' + encodeURIComponent(token) + '/pdf')}
                  target="_blank" rel="noopener">{t('report_pdf')}</a>
              )}
              <p className="hint">{report.centre ? t('report_help_centre', { centre: report.centre }) : t('report_help')}</p>
            </div>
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
