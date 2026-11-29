import { useEffect, useState } from 'react';
import { request } from '../api';
import { useT } from '../i18n';
import InspectionRow from '../components/home/InspectionRow';
import RegisterForm from '../components/login/RegisterForm';
import StaffCards from '../components/home/StaffCards';
import { localizedError } from '../localizedCopy';
import { resumeInspection } from './Inspection';

// Inicio tras identificarse: saludo, botón de nueva inspección y las de hoy. Con reception, la vista de recepción:
// «Nueva entrada» (matrícula, ficha y mecánico) y todas las entradas del taller con su mecánico.
export default function Home({ technician, onStart, reception = false, notice }) {
  const { t, lang } = useT();
  const [state, setState] = useState({});
  // Recepción da de alta a los técnicos de su centro (el mecánico acerca su tarjeta a este móvil para vincularla).
  const [registering, setRegistering] = useState(false);
  const [registered, setRegistered] = useState('');
  const [registerError, setRegisterError] = useState(null);
  const [registerBusy, setRegisterBusy] = useState(false);
  async function register(body) {
    setRegisterBusy(true);
    setRegisterError(null);
    try {
      const { technician: created } = await request('/technicians', { method: 'POST', body });
      setRegistered(t('technician_created', { name: created.name, workshop: created.workshop }));
      setRegistering(false);
    } catch (failure) {
      setRegisterError(failure);
    } finally {
      setRegisterBusy(false);
    }
  }
  // El mecánico no crea inspecciones: le llegan de recepción. Su lista se refresca sola para ver las nuevas.
  useEffect(() => {
    let ignore = false;
    const load = () => request('/inspections').then(
      (list) => { if (!ignore) setState({ list }); },
      () => { if (!ignore) setState((current) => (current.list ? current : { error: true })); },
    );
    load();
    const timer = reception ? null : setInterval(() => { if (!document.hidden) load(); }, 10000);
    return () => { ignore = true; clearInterval(timer); };
  }, [reception]);

  const { list, error } = state;
  const today = new Date().toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long' });
  return (
    <>
      <div className="intro">
        <p className="intro-kicker">{technician.workshop ? technician.workshop + ' · ' : ''}{today}</p>
        <h1>{t('hello', { name: technician.name })}</h1>
        <p>{t(reception ? 'reception_subtitle' : 'mechanic_subtitle')}</p>
      </div>
      {(registered || notice) && <p className="feedback ok" role="status">{registered || notice}</p>}
      {reception && (
        <button className="start-card" onClick={onStart}>
          <span className="start-icon" aria-hidden="true">+</span>
          <span className="start-text">
            <strong>{t('new_entry')}</strong>
            <small>{t('new_entry_hint')}</small>
          </span>
          <span className="start-arrow" aria-hidden="true">›</span>
        </button>
      )}
      {reception && (registering ? (
        <section className="panel">
          {registerError && <p className="feedback error" role="alert">{localizedError(registerError, t)}</p>}
          <RegisterForm busy={registerBusy} onRegister={register} onCancel={() => { setRegistering(false); setRegisterError(null); }} />
        </section>
      ) : (
        <button type="button" className="secondary wide add-technician" onClick={() => { setRegistered(''); setRegistering(true); }}>
          {t('add_technician')}
        </button>
      ))}
      {reception && <StaffCards />}
      <section className="panel">
        <h2>{t(reception ? 'entries_today' : 'today')}{list && <span className="count"> · {list.length}</span>}</h2>
        {error ? <p className="hint">{t('list_error')}</p>
          : !list ? <div role="status" aria-label={t('loading_list')}>{[1, 2].map((key) => <span key={key} className="skeleton skeleton-row" />)}</div>
          : list.length === 0 ? <p className="hint">{t(reception ? 'no_inspections' : 'no_assigned')}</p>
          : <ul className="inspection-list">{list.map((item) => <li key={item.id}><InspectionRow item={item} reception={reception}
            onResume={() => { resumeInspection(item); onStart(); }} /></li>)}</ul>}
      </section>
    </>
  );
}
