import { localizedError } from '../localizedCopy';
import { useEffect, useRef, useState } from 'react';
import { request, uploadWalkaround } from '../api';
import { useT } from '../i18n';
import TyreLoader from '../components/common/TyreLoader';
import ConfirmedStep from '../components/inspection/ConfirmedStep';
import Stopwatch from '../components/common/Stopwatch';
import { startTimer, stopTimer } from '../stopwatch';
import { guideMode, say } from '../voice';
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
const REVIEW_STEP = 6;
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
// Desde la lista de hoy: retoma la inspección de esa matrícula (la revisión si ya está lista).
export function resumeInspection(item) {
  // El paso se calcula al cargar la inspección: donde se dejó, no siempre desde la primera rueda.
  // Recién asignada por recepción: empieza por el aviso de las ruedas giradas.
  remember({ plate: item.plate, country: item.country, step: 'auto', briefed: !(item.received && item.status === 'draft'),
    confirmedId: item.report_url ? item.id : undefined, reportUrl: item.report_url ?? undefined });
}

// Primer paso pendiente: la primera rueda sin sus dos fotos o sin profundidad; si están las cuatro, el vídeo;
// y la revisión si ya está lista.
function pendingStep(inspection) {
  if (inspection.status === 'ready_for_review') return REVIEW_STEP;
  const missing = codes.findIndex((code) => {
    const tyre = inspection.tyres.find((item) => item.code === code);
    return !(tyre?.photos?.sidewall && tyre?.photos?.tread && tyre?.depth);
  });
  return missing === -1 ? VIDEO_STEP : missing + 1;
}

// Tras recargar no hay previsualizaciones: se marcan como hechas las fotos y el vídeo que ya tiene el backend.
function slotsFrom(inspection) {
  const slots = {};
  for (const tyre of inspection.tyres) {
    for (const view of ['sidewall', 'tread']) {
      if (tyre.photos?.[view] || tyre.analysis_status !== 'pending') slots['tyre-' + tyre.code + '-' + view] = { state: 'done' };
    }
  }
  for (const tyre of inspection.tyres) {
    for (const { zone } of tyre.evidence ?? []) slots['evidence-' + tyre.code + '-' + zone] = { state: 'done' };
  }
  if (inspection.video && inspection.video.analysis_status !== 'uploading') {
    slots.video = { state: inspection.video.analysis_status === 'failed' ? 'error' : 'done' };
  }
  return slots;
}

// Página del mecánico: guarda el estado de la inspección y decide qué paso se ve.
// reception: recepción registra la entrada y la asigna a un mecánico (onAssigned con el aviso); no hace la revisión.
export default function Inspection({ reception = false, onAssigned }) {
  const { t, lang } = useT();
  const [inspection, setInspection] = useState(null);
  const [step, setStep] = useState(0);
  const [briefed, setBriefed] = useState(false); // aviso del volante visto
  const [direction, setDirection] = useState('forward'); // sentido de la animación entre pasos
  const [slots, setSlots] = useState({}); // archivo elegido por hueco: { tyre1: { preview, state }, video: … }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [mechanics, setMechanics] = useState(null); // recepción: a quién se puede asignar la entrada
  useEffect(() => {
    if (reception) request('/technicians').then(setMechanics, () => setMechanics([]));
  }, [reception]);
  const [resuming, setResuming] = useState(() => Boolean(savedInspection()));
  const [country, setCountry] = useState(); // país de la matrícula elegido; el backend aún no lo devuelve
  // Contrato v2: todo cuelga de la matrícula (docs/CONTRATO.md).
  const base = inspection && '/vehicles/' + encodeURIComponent(inspection.vehicle.plate);
  const reload = async () => setInspection(await request(base + '/inspection'));

  // Retoma la inspección guardada al montar.
  useEffect(() => {
    const saved = savedInspection();
    if (!saved) return;
    const read = saved.confirmedId
      ? request('/inspections/' + encodeURIComponent(saved.confirmedId) + '/email').then((report) => ({
          id: saved.confirmedId, status: 'confirmed', video: null, tyres: [], history: [],
          vehicle: { plate: saved.plate, country: saved.country }, report, delivery: report.delivery,
        }))
      : request('/vehicles/' + encodeURIComponent(saved.plate) + '/inspection');
    read
      .then((value) => {
        setInspection(value);
        setSlots(slotsFrom(value));
        setStep(saved.step === 'auto' ? pendingStep(value) : saved.step);
        setBriefed(saved.briefed);
        setCountry(saved.country);
      })
      .catch(() => {
        forgetInspection();
        // Una confirmada que no se puede cargar se abre en su informe, no en el formulario de matrícula.
        if (saved.reportUrl) window.location.assign(saved.reportUrl);
      })
      .finally(() => setResuming(false));
  }, []);

  // Guarda dónde vamos; al confirmar (o sin inspección) se olvida.
  useEffect(() => {
    if (resuming) return;
    if (!inspection || inspection.status === 'confirmed') forgetInspection();
    else remember({ plate: inspection.vehicle.plate, country, step, briefed });
  }, [inspection?.vehicle.plate, inspection?.status, step, briefed, resuming, country]);

  // Guía por voz: al terminar el análisis (pasa a «por revisar» mientras se ve), «Todo listo. Revisa y confirma».
  const lastStatus = useRef(null);
  useEffect(() => {
    const status = inspection?.status;
    if (lastStatus.current === 'draft' && status === 'ready_for_review' && !reception
        && inspection.review_mode !== 'automatic' && guideMode() === 'voice') say(['review'], lang);
    lastStatus.current = status ?? null;
  }, [inspection?.status]);

  // Cronómetro: arranca cuando el mecánico empieza por las ruedas y para al confirmar.
  useEffect(() => {
    if (!inspection?.id || reception) return;
    if (inspection.status === 'confirmed') stopTimer(inspection.id);
    else if (briefed) startTimer(inspection.id);
  }, [inspection?.id, inspection?.status, briefed]);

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
      setError(failure);
    } finally {
      setBusy(false);
    }
  }

  // Ficha de la matrícula si está en la base de datos; false si no; null si la consulta falla (el error ya se muestra).
  async function lookup(plate) {
    setBusy(true);
    setError('');
    try {
      return await request('/vehicles/' + encodeURIComponent(plate));
    } catch (failure) {
      if (failure.status === 404) return false;
      setError(failure);
      return null;
    } finally {
      setBusy(false);
    }
  }

  function create(body) {
    return run(async () => {
      const created = await request('/inspections', { method: 'POST', body });
      if (reception) {
        onAssigned(t('entry_assigned', { plate: created.vehicle.plate, name: created.technician?.name ?? '' }));
        return;
      }
      setInspection(created);
      setCountry(body.country);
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
  // Devuelve la respuesta del backend (el vídeo de la banda trae los mm) o undefined si falla.
  async function upload(key, suffix, file, fields = {}) {
    const preview = URL.createObjectURL(file);
    const setSlot = (state) => setSlots((current) => ({ ...current, [key]: { preview, state } }));
    setSlots((current) => {
      if (current[key]?.preview) URL.revokeObjectURL(current[key].preview);
      return { ...current, [key]: { preview, state: 'uploading' } };
    });
    const data = new FormData();
    data.set('file', file);
    for (const [name, value] of Object.entries(fields)) data.set(name, value);
    try {
      const result = key === 'video' && import.meta.env.MODE !== 'mock'
        ? await uploadWalkaround(base, file)
        : await request(base + suffix, { method: 'POST', body: data });
      setSlot('done');
      if (key === 'video') await reload();
      return result;
    } catch (failure) {
      setSlot('error');
      setError(failure);
    }
  }

  // Pie de rey dictado: el backend transcribe el audio y devuelve los mm de cada zona.
  function dictate(code, file) {
    const data = new FormData();
    data.set('file', file);
    return request(base + '/tyres/' + code + '/caliper', { method: 'POST', body: data });
  }

  // Guarda la profundidad de la rueda (a mano, dictada o con las fotos de las ranuras) y pasa a la siguiente.
  function saveWheel(code, depth, source, extra = {}) {
    return run(async () => {
      await request(base + '/tyres/' + code, { method: 'PATCH', body: { depth, source, ...extra } });
      await reload();
      next();
    });
  }

  // Desde la primera rueda, «Atrás» vuelve al aviso de las ruedas giradas (no hay rueda 0).
  const back = () => { setDirection('back'); if (step <= 1) setBriefed(false); else setStep(step - 1); };
  const next = () => { setDirection('forward'); setStep(step + 1); };

  let content;
  if (resuming) {
    content = <TyreLoader label={t('resuming')} />;
  } else if (!inspection) {
    content = <VehicleForm busy={busy} lookup={lookup} create={create} mechanics={reception ? mechanics ?? [] : null} />;
  } else if (inspection.status === 'confirmed') {
    content = <ConfirmedStep inspectionId={inspection.id} reportUrl={inspection.report.public_url} initialDelivery={inspection.delivery} />;
  } else if (!briefed) {
    content = <SteeringNotice chooseGuide={inspection.review_mode !== 'automatic'}
      onContinue={() => { setStep(Math.max(step, 1)); setBriefed(true); }} />;
  } else if (step < VIDEO_STEP) {
    const code = codes[step - 1];
    content = <WheelStep key={step} code={code} depth={inspection.tyres.find((tyre) => tyre.code === code)?.depth}
      auto={inspection.review_mode === 'automatic'}
      threshold={inspection.threshold_mm ?? 1.6} slots={slots} upload={upload} busy={busy} back={back}
      dictate={(file) => dictate(code, file)} save={(depth, source, extra) => saveWheel(code, depth, source, extra)}
      goTo={(code) => { const target = codes.indexOf(code) + 1; setDirection(target < step ? 'back' : 'forward'); setStep(target); }} />;
  } else if (step === VIDEO_STEP) {
    const videoStatus = inspection.video?.analysis_status;
    // Con el vídeo ya subido se puede ir revisando: los daños llegan a la revisión cuando acaba el análisis.
    const canReview = !!videoStatus && videoStatus !== 'uploading';
    content = <VideoStep slot={slots.video} failed={videoStatus === 'failed'} canReview={canReview}
      analysing={canReview && !['done', 'failed'].includes(videoStatus)}
      ready={inspection.status === 'ready_for_review'}
      upload={upload} back={back} next={next} />;
  } else {
    content = <ReviewStep inspection={inspection} busy={busy} update={update} back={back}
      retake={(code) => { setDirection('back'); setStep(codes.indexOf(code) + 1); }} />;
  }

  return (
    <>
      <div className="intro">
        <h1>{t('title')}</h1>
        {inspection ? <VehicleSummary vehicle={inspection.vehicle} history={inspection.history} country={country} /> : <p>{t('subtitle')}</p>}
      </div>
      {inspection?.status !== 'confirmed' && (
        <Progress step={step} total={TOTAL_STEPS} aside={inspection?.id && <Stopwatch inspectionId={inspection.id} />} />
      )}
      {error && <p className="feedback error" role="alert">{localizedError(error, t)}</p>}
      <div key={step + (briefed ? '' : '-aviso')} className={'step ' + direction}>{content}</div>
    </>
  );
}
