import { useEffect, useState } from 'react';
import { request } from '../api';
import { useT } from '../i18n';
import DamageList from '../components/report/DamageList';
import TyreList from '../components/report/TyreList';

// Informe público para el cliente (/r/{token}).
export default function Report({ token }) {
  const { t } = useT();
  const [state, setState] = useState({});
  useEffect(() => {
    let ignore = false;
    request('/reports/' + encodeURIComponent(token)).then(
      (report) => { if (!ignore) setState({ report }); },
      (error) => { if (!ignore) setState({ error: error.message }); },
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
      {error ? <p role="alert" className="feedback error">{error}</p> :
        !report ? <p role="status">{t('loading')}</p> : (
          <section className="panel">
            <TyreList tyres={report.tyres} />
            {report.video_analysis_status === 'failed'
              ? <p className="hint">{t('video_failed_review')}</p>
              : <DamageList damages={report.damages} />}
          </section>
        )}
    </>
  );
}
