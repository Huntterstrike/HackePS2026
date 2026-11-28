import { useEffect, useState } from 'react';
import { request, uploadWalkaround } from '../api';
import { useT } from '../i18n';
import TyreLoader from '../components/common/TyreLoader';
import ConfirmedStep from '../components/inspection/ConfirmedStep';
import Progress from '../components/inspection/Progress';
import ReviewStep from '../components/inspection/ReviewStep';
import SteeringNotice from '../components/inspection/SteeringNotice';
import VehicleForm from '../components/inspection/VehicleForm';
import VehicleSummary from '../components/inspection/VehicleSummary';
import VideoStep from '../components/inspection/VideoStep';
import WheelStep from '../components/inspection/WheelStep';

// Paso 0 = matrícula, 1–4 = ruedas, 5 = vídeo, 6 = revisión.
// Orden de captura dando la vuelta al coche: delantera izquierda, delantera derecha, trasera izquierda, trasera derecha.
const codes = ['di', 'dd', 'ti', 'td'];
const VIDEO_STEP = 5;
const TOTAL_STEPS = 7;

// La inspección en curso se guarda en sessionStorage: si Chrome recarga la página (p. ej. al volver
// de otra app), se retoma en el mismo paso en lugar de volver al inicio.
const SAVED = 'inspection';
export function savedInspection() {
  try { return JSON.parse(sessionStorage.getItem(SAVED)); } catch { return null; }
}
export function forgetInspection() {
  try { sessionStorage.removeItem(SAVED); } catch {}
}
function remember(value) {
  try { sessionStorage.setItem(SAVED, JSON.stringify(value)); } catch {}
}

// Tras recargar no hay previsualizaciones: se marcan como hechas las fotos y el vídeo que ya tiene el backend.
function slotsFrom(inspection) {
  const slots = {};
  for (const tyre of inspection.tyres) {
    for (const view of ['sidewall', 'tread']) {
      if (tyre.photos?.[view] || tyre.analysis_status !== 'pending') slots['tyre-' + tyre.code + '-' + view] = { state: 'done' };
    }
  }
  if (inspection.video && inspection.video.analysis_status !== 'uploading') {
    slots.video = { state: inspection.video.analysis_status === 'failed' ? 'error' : 'done' };
  }
  return slots;
}

// Página del mecánico: guarda el estado de la inspección y decide qué paso se ve.
export default function Inspection() {
  const { t } = useT();
  const [inspection, setInspection] = useState(null);
  const [step, setStep] = useState(0);
  const [briefed, setBriefed] = useState(false); // aviso del volante visto
  const [direction, setDirection] = useState('forward'); // sentido de la animación entre pasos
  const [slots, setSlots] = useState({}); // archivo elegido por hueco: { tyre1: { preview, state }, video: … }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [resuming, setResuming] = useState(() => Boolean(savedInspection()));
  // Contrato v2: todo cuelga de la matrícula (docs/CONTRATO.md).
  const base = inspection && '/vehicles/' + encodeURIComponent(inspection.vehicle.plate);
  const reload = async () => setInspection(await request(base + '/inspection'));

  // Retoma la inspección guardada al montar.
  useEffect(() => {
    const saved = savedInspection();
    if (!saved) return;
    request('/vehicles/' + encodeURIComponent(saved.plate) + '/inspection')
      .then((value) => {
        setInspection(value);
        setSlots(slotsFrom(value));
        setStep(saved.step);
        setBriefed(saved.briefed);
      })
      .catch(forgetInspection)
      .finally(() => setResuming(false));
  }, []);

  // Guarda dónde vamos; al confirmar (o sin inspección) se olvida.
  useEffect(() => {
    if (resuming) return;
    if (!inspection || inspection.status === 'confirmed') forgetInspection();
    else remember({ plate: inspection.vehicle.plate, step, briefed });
  }, [inspection?.vehicle.plate, inspection?.status, step, briefed, resuming]);

  // El móvil puede pausar los temporizadores en segundo plano.
  useEffect(() => {
    if (!base || step < VIDEO_STEP || inspection.status !== 'draft') return;
    let stopped = false;
    let pending = false;
    const refresh = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const current = await request(base + '/inspection');
        if (!stopped) setInspection(current);
      } catch {
        // La próxima consulta recupera los fallos de conexión puntuales.
      } finally {
        pending = false;
      }
    };
    const timer = setInterval(refresh, 2000);
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('focus', refresh);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', refresh);
      window.removeEventListener('focus', refresh);
    };
  }, [inspection?.status, step, base]);

  async function run(action) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function create(body) {
    return run(async () => {
      setInspection(await request('/inspections', { method: 'POST', body }));
      setStep(1);
    });
  }

  function update(suffix, method, body) {
    return run(async () => {
      await request(base + suffix, { method, body });
      await reload();
    });
  }

  // Cada archivo se sube al momento sin bloquear la pantalla; el análisis llega después por polling.
  async function upload(key, suffix, file) {
    const preview = URL.createObjectURL(file);
    const setSlot = (state) => setSlots((current) => ({ ...current, [key]: { preview, state } }));
    setSlots((current) => {
      if (current[key]?.preview) URL.revokeObjectURL(current[key].preview);
      return { ...current, [key]: { preview, state: 'uploading' } };
    });
    const data = new FormData();
    data.set('file', file);
    try {
      try {
        if (key === 'video' && import.meta.env.MODE !== 'mock') await uploadWalkaround(base, file);
        else await request(base + suffix, { method: 'POST', body: data });
      } catch (failure) {
        // shortcut: el backend aún no tiene …/tyres/{rueda}/sidewall|tread; se reenvía a …/tyres/{rueda} con `view`. Quitar cuando las tenga.
        const view = suffix.match(/\/tyres\/\w+\/(sidewall|tread)$/)?.[1];
        if (failure.status !== 404 || !view) throw failure;
        data.set('view', view);
        await request(base + suffix.replace('/' + view, ''), { method: 'POST', body: data });
      }
      setSlot('done');
      if (key === 'video') await reload();
    } catch (failure) {
      setSlot('error');
      setError(failure.message);
    }
  }

  const back = () => { setDirection('back'); setStep(step - 1); };
  const next = () => { setDirection('forward'); setStep(step + 1); };

  let content;
  if (resuming) {
    content = <TyreLoader label={t('resuming')} />;
  } else if (!inspection) {
    content = <VehicleForm busy={busy} create={create} />;
  } else if (inspection.status === 'confirmed') {
    content = <ConfirmedStep reportUrl={inspection.report.public_url} />;
  } else if (!briefed) {
    content = <SteeringNotice onContinue={() => setBriefed(true)} />;
  } else if (step < VIDEO_STEP) {
    content = <WheelStep key={step} code={codes[step - 1]} slots={slots}
      upload={upload} back={back} next={next} />;
  } else if (step === VIDEO_STEP) {
    const videoStatus = inspection.video?.analysis_status;
    const canReview = ['done', 'failed'].includes(videoStatus);
    content = <VideoStep slot={slots.video} failed={videoStatus === 'failed'} canReview={canReview}
      ready={inspection.status === 'ready_for_review'}
      upload={upload} back={back} next={next} />;
  } else {
    content = <ReviewStep inspection={inspection} busy={busy} update={update} back={back} />;
  }

  return (
    <>
      <div className="intro">
        <h1>{t('title')}</h1>
        {inspection ? <VehicleSummary vehicle={inspection.vehicle} history={inspection.history} /> : <p>{t('subtitle')}</p>}
      </div>
      {inspection?.status !== 'confirmed' && <Progress step={step} total={TOTAL_STEPS} />}
      {error && <p className="feedback error" role="alert">{error}</p>}
      <div key={step + (briefed ? '' : '-aviso')} className={'step ' + direction}>{content}</div>
    </>
  );
}
