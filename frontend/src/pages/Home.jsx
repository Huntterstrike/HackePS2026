import { useEffect, useState } from 'react';
import { request } from '../api';
import { useT } from '../i18n';
import InspectionRow from '../components/home/InspectionRow';
import { resumeInspection } from './Inspection';

// Inicio del técnico tras identificarse: saludo, botón de nueva inspección y las inspecciones de hoy.
export default function Home({ technician, onStart }) {
  const { t, lang } = useT();
  const [state, setState] = useState({});
  useEffect(() => {
    let ignore = false;
    request('/inspections').then(
      (list) => { if (!ignore) setState({ list }); },
      () => { if (!ignore) setState({ error: true }); }, // p. ej. el backend aún no tiene GET /inspections
    );
    return () => { ignore = true; };
  }, []);

  const { list, error } = state;
  const today = new Date().toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long' });
  return (
    <>
      <div className="intro">
        <p className="intro-kicker">{today}</p>
        <h1>{t('hello', { name: technician.name })}</h1>
        <p>{t('home_subtitle')}</p>
      </div>
      <button className="start-card" onClick={onStart}>
        <span className="start-icon" aria-hidden="true">+</span>
        <span className="start-text">
          <strong>{t('new_inspection')}</strong>
          <small>{t('start_hint')}</small>
        </span>
        <span className="start-arrow" aria-hidden="true">›</span>
      </button>
      <section className="panel">
        <h2>{t('today')}{list && <span className="count"> · {list.length}</span>}</h2>
        {error ? <p className="hint">{t('list_error')}</p>
          : !list ? <div role="status" aria-label={t('loading_list')}>{[1, 2].map((key) => <span key={key} className="skeleton skeleton-row" />)}</div>
          : list.length === 0 ? <p className="hint">{t('no_inspections')}</p>
          : <ul className="inspection-list">{list.map((item) => <li key={item.id}><InspectionRow item={item} onResume={() => { resumeInspection(item); onStart(); }} /></li>)}</ul>}
      </section>
    </>
  );
}
