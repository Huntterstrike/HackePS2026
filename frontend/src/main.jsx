import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { request } from './api';
import './styles.css';

const wheels = {
  front_left: 'Delantera izquierda',
  front_right: 'Delantera derecha',
  rear_left: 'Trasera izquierda',
  rear_right: 'Trasera derecha',
};
const zones = {
  inner_mm: 'Interior',
  center_mm: 'Centro',
  outer_mm: 'Exterior',
};
const treadStatus = {
  illegal: 'Bajo el mínimo',
  replace: 'Cambiar',
  plan: 'Planificar cambio',
  ok: 'Correcto',
};
const formatDepth = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 2 });

function DepthBadge({ depth }) {
  return (
    <span className={'depth ' + depth.status}>
      {formatDepth.format(depth.min_mm)} mm · {treadStatus[depth.status]}
    </span>
  );
}

function Shell({ children }) {
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="wordmark" href="/">Rodi<span>Vision</span></a>
          <span className="demo-label">Prototipo · Datos simulados</span>
        </div>
      </header>
      <main>{children}</main>
    </>
  );
}

function VehicleForm({ create, busy }) {
  function submit(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const vehicle = {
      plate: data.get('plate').trim().toUpperCase(),
      make: data.get('make').trim(),
      model: data.get('model').trim(),
    };
    create({ vehicle, moment: 'check_in' });
  }

  return (
    <section className="panel">
      <h2>Datos del vehículo</h2>
      <form onSubmit={submit}>
        <div className="vehicle-fields">
          <label>Matrícula<input name="plate" placeholder="0000 XXX" maxLength={20} required /></label>
          <label>Marca<input name="make" placeholder="SEAT" maxLength={80} required /></label>
          <label>Modelo<input name="model" placeholder="León" maxLength={80} required /></label>
        </div>
        <p className="hint">Usa una matrícula de ejemplo para probar el flujo.</p>
        <button disabled={busy}>{busy ? 'Creando…' : 'Crear inspección'}</button>
      </form>
    </section>
  );
}

function MediaInput({ label, ready, busy, type, onFile }) {
  return (
    <label className="media">
      <span>{label}{ready && <small> · Recibido</small>}</span>
      <input
        type="file"
        accept={type + '/*'}
        capture="environment"
        disabled={busy}
        onChange={(event) => {
          const file = event.currentTarget.files[0];
          if (file) onFile(file);
          event.currentTarget.value = '';
        }}
      />
    </label>
  );
}

function TyreReview({ tyre, busy, save }) {
  const { depth, position } = tyre;
  return (
    <article className="tile">
      <h3>{wheels[position]}</h3>
      <p className="hint">{tyre.spec.raw_text}</p>
      <DepthBadge depth={depth} />
      <form onSubmit={(event) => {
        event.preventDefault();
        const numbers = new FormData(event.currentTarget);
        save(Object.fromEntries(Object.keys(zones).map((key) => [key, Number(numbers.get(key))])));
      }}>
        <div className="zone-fields" key={Object.keys(zones).map((key) => depth[key]).join(',')}>
          {Object.entries(zones).map(([key, label]) => (
            <label key={key}>
              {label}
              <input name={key} type="number" min="0" max="30" step="0.01" defaultValue={depth[key]} required />
            </label>
          ))}
        </div>
        <button className="secondary" disabled={busy}>Guardar rueda</button>
      </form>
    </article>
  );
}

function Inspection() {
  const [inspection, setInspection] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reviewing, setReviewing] = useState(false);
  const path = inspection ? '/inspections/' + inspection.id : '/inspections';

  async function run(action, message) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
      setNotice(message);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function update(suffix, method, body, message) {
    return run(async () => {
      await request(path + suffix, { method, body });
      setInspection(await request(path));
    }, message);
  }

  function upload(suffix, file, kind) {
    const data = new FormData();
    data.set('file', file);
    if (kind) data.set('kind', kind);
    return update(suffix, 'POST', data, 'Archivo recibido.');
  }

  return (
    <Shell>
      <div className="intro">
        <h1>Inspección de entrada</h1>
        <p>{inspection ? [inspection.vehicle.plate, inspection.vehicle.make, inspection.vehicle.model].join(' · ') :
          'Captura los neumáticos y haz una vuelta alrededor del vehículo.'}</p>
      </div>
      {error && <p className="feedback error" role="alert">{error}</p>}
      <div className="sr-only" role="status">{notice}</div>
      {!inspection ? (
        <VehicleForm busy={busy} create={(body) => run(async () => {
          const { id } = await request(path, { method: 'POST', body });
          setInspection(await request(path + '/' + id));
        }, 'Inspección creada.')} />
      ) : inspection.status === 'confirmed' ? (
        <section className="panel">
          <h2>Inspección confirmada</h2>
          <p>El informe está listo para consultar.</p>
          <a className="button" href={inspection.report.public_url}>Abrir informe</a>
        </section>
      ) : reviewing ? (
        <section className="panel">
          <h2>Revisar inspección</h2>
          <p className="hint">Profundidad en milímetros. Guarda cada rueda que corrijas.</p>
          <div className="wheel-grid">
            {inspection.tyres.map((tyre) => (
              <TyreReview key={tyre.position} tyre={tyre} busy={busy}
                save={(depth) => update('/tyres/' + tyre.position, 'PATCH', { depth }, 'Rueda guardada.')} />
            ))}
          </div>
          <h3>Daños de la vuelta 360°</h3>
          {inspection.damages.map((damage) => (
            <label key={damage.id} className="check">
              <input type="checkbox" checked={damage.confirmed} disabled={busy}
                onChange={(event) => update('/damages/' + damage.id, 'PATCH',
                  { confirmed: event.target.checked }, 'Daño revisado.')} />
              Incluir en el informe: {damage.description}
            </label>
          ))}
          <div className="actions">
            <button className="secondary" disabled={busy} onClick={() => setReviewing(false)}>Volver a capturas</button>
            <button disabled={busy} onClick={() => update('/confirm', 'POST', { send: false }, 'Inspección confirmada.')}>
              Confirmar inspección
            </button>
          </div>
        </section>
      ) : (
        <section className="panel">
          <h2>Capturas</h2>
          <p className="hint">Adjunta una foto del flanco y otra de la banda de cada rueda.</p>
          <div className="wheel-grid">
            {inspection.tyres.map((tyre) => (
              <article className="tile" key={tyre.position}>
                <h3>{wheels[tyre.position]}</h3>
                {[['sidewall', 'Flanco'], ['tread', 'Banda de rodadura']].map(([kind, label]) => (
                  <MediaInput key={kind} label={label} busy={busy} type="image"
                    ready={tyre.photos.some((photo) => photo.kind === kind)}
                    onFile={(file) => upload('/tyres/' + tyre.position + '/photos', file, kind)} />
                ))}
              </article>
            ))}
          </div>
          <h3>Carrocería</h3>
          <MediaInput label="Vídeo de la vuelta 360°" busy={busy} ready={Boolean(inspection.video)}
            type="video" onFile={(file) => upload('/video', file)} />
          <div className="actions">
            <button disabled={busy || inspection.status !== 'ready_for_review'} onClick={() => setReviewing(true)}>
              Revisar resultados
            </button>
          </div>
        </section>
      )}
    </Shell>
  );
}

function Report({ token }) {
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
    <Shell>
      <div className="intro">
        <h1>Informe de inspección</h1>
        {report && <p>{report.vehicle.make} {report.vehicle.model}</p>}
      </div>
      {error ? <p role="alert" className="feedback error">{error}</p> :
        !report ? <p role="status">Cargando informe…</p> : (
          <section className="panel">
            <h2>Neumáticos</h2>
            <div className="wheel-grid">
              {report.tyres.map((tyre) => (
                <article key={tyre.position} className="tile">
                  <h3>{wheels[tyre.position]}</h3>
                  <DepthBadge depth={tyre.depth} />
                </article>
              ))}
            </div>
            <h2 className="report-damages">Carrocería</h2>
            {report.damages.length > 0 ? (
              <ul>{report.damages.map((damage) => <li key={damage.part}>{damage.description}</li>)}</ul>
            ) : <p>Sin daños confirmados.</p>}
          </section>
        )}
    </Shell>
  );
}

const reportPath = window.location.pathname.match(/^\/r\/([\w-]+)\/?$/);
createRoot(document.getElementById('root')).render(reportPath ? <Report token={reportPath[1]} /> : <Inspection />);
