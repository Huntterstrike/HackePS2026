import { useEffect, useState } from 'react';
import { request } from '../api';
import { useT } from '../i18n';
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
  // Contrato v2: todo cuelga de la matrícula (docs/CONTRATO.md).
  const base = inspection && '/vehicles/' + encodeURIComponent(inspection.vehicle.plate);
  const reload = async () => setInspection(await request(base + '/inspection'));

  // El backend analiza en segundo plano: consultamos hasta que la inspección esté lista para revisar.
  useEffect(() => {
    if (!inspection || step < VIDEO_STEP || inspection.status !== 'draft') return;
    const timer = setInterval(() => reload().catch(() => {}), 2000);
    return () => clearInterval(timer);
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
      await request(base + suffix, { method: 'POST', body: data });
      setSlot('done');
    } catch (failure) {
      setSlot('error');
      setError(failure.message);
    }
  }

  const back = () => { setDirection('back'); setStep(step - 1); };
  const next = () => { setDirection('forward'); setStep(step + 1); };

  let content;
  if (!inspection) {
    content = <VehicleForm busy={busy} create={create} />;
  } else if (inspection.status === 'confirmed') {
    content = <ConfirmedStep reportUrl={inspection.report.public_url} />;
  } else if (!briefed) {
    content = <SteeringNotice onContinue={() => setBriefed(true)} />;
  } else if (step < VIDEO_STEP) {
    content = <WheelStep key={step} code={codes[step - 1]} slots={slots}
      upload={upload} back={back} next={next} />;
  } else if (step === VIDEO_STEP) {
    content = <VideoStep slot={slots.video} ready={inspection.status === 'ready_for_review'}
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
