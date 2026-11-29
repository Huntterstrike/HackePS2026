import { useState } from 'react';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import Capture from './Capture';
import CarMap from './CarMap';
import DictateButton from './DictateButton';
import TreadVideoWear from './TreadVideoWear';

// Dos capturas por rueda: el flanco (la rueda entera de frente) y la banda de rodadura: foto en la revisión
// semi-manual, vídeo con la linterna en la automática.
const views = ['sidewall', 'tread'];
const CODES = ['di', 'dd', 'ti', 'td'];
const zones = ['inner_mm', 'center_mm', 'outer_mm'];
const ZONE = { inner_mm: 'inner', center_mm: 'center', outer_mm: 'outer' }; // nombre de la zona en el contrato
const TREAD_VIDEO_SECONDS = 15;

// Admite coma decimal («2,1»); null si no es una medida válida.
const parse = (text) => {
  const value = Number(String(text).trim().replace(',', '.'));
  return text !== '' && Number.isFinite(value) && value >= 0 && value <= 30 ? value : null;
};

// Paso de una rueda: las dos capturas, la profundidad y, si alguna zona queda bajo el umbral del cliente, la
// evidencia. Semi-manual: mm con el pie de rey (a mano o dictados) y foto del pie de rey en esa ranura.
// Automática (`auto`): el vídeo de la banda da los mm (se pueden corregir) y su fotograma hace de evidencia.
export default function WheelStep({ code, depth, threshold, slots, upload, dictate, save, busy, back, goTo, auto = false }) {
  const { t, lang } = useT();
  const [values, setValues] = useState(() => Object.fromEntries(zones.map((key) => [key, depth?.[key] ?? ''])));
  const [source, setSource] = useState(['caliper_audio', 'video_auto'].includes(depth?.source) ? depth.source : 'manual');
  const [dictation, setDictation] = useState(''); // '' | 'sending' | 'error' | 'silence'
  const [estimate, setEstimate] = useState(depth?.source === 'video_auto' ? depth.estimate ?? {} : null);
  const [measuring, setMeasuring] = useState(false);

  const taken = (key) => ['uploading', 'done'].includes(slots[key]?.state);
  const photo = (wheel, view) => 'tyre-' + wheel + '-' + view;
  const evidence = (zone) => 'evidence-' + code + '-' + ZONE[zone];
  const numbers = Object.fromEntries(zones.map((key) => [key, parse(values[key])]));
  const measured = zones.every((key) => numbers[key] !== null);
  const below = zones.filter((key) => numbers[key] !== null && numbers[key] < threshold);
  // Con los mm del vídeo, el backend ya guarda el fotograma como evidencia; si se corrigen a mano, foto del pie de rey.
  const videoEvidence = auto && source === 'video_auto';
  const ready = views.every((view) => taken(photo(code, view))) && measured && !measuring
    && (videoEvidence || below.every((key) => taken(evidence(key))));
  // Avance de las 4 ruedas: hecha cuando tiene sus dos capturas.
  const progress = Object.fromEntries(CODES.map((wheel) => [wheel,
    wheel === code ? 'current' : views.every((view) => taken(photo(wheel, view))) ? 'done' : 'pending']));
  const mm = new Intl.NumberFormat(lang);
  const fill = (heard) => setValues(Object.fromEntries(zones.map((key) => [key, heard[key] == null ? '' : mm.format(heard[key])])));

  async function onAudio(file) {
    setDictation('sending');
    try {
      fill(await dictate(file));
      setSource('caliper_audio');
      setDictation('');
    } catch {
      setDictation('error');
    }
  }

  // Revisión automática: el backend mide la banda en el vídeo (unos segundos) y devuelve los mm.
  async function onTreadVideo(file) {
    setMeasuring(true);
    const result = await upload(photo(code, 'tread'), '/tyres/' + code + '/tread-video', file);
    setMeasuring(false);
    if (!result) return; // el error ya se enseña arriba; se puede repetir el vídeo o escribir los mm
    fill(result);
    setSource('video_auto');
    setEstimate(result);
  }

  let hint;
  if (auto) {
    hint = measuring ? t('video_measuring')
      : estimate && source === 'video_auto' ? t('video_estimated', { confidence: t('confidence_' + (estimate.confidence_label ?? 'low')) })
      : t('video_depth_hint');
  } else {
    hint = dictation === 'sending' ? t('transcribing') : dictation ? t('dictate_' + dictation) : t('dictate_hint');
  }
  const twi = auto && source === 'video_auto' && estimate?.warnings?.includes('twi_at_surface');

  return (
    <section className="panel">
      <div className="wheel-head">
        <CarMap progress={progress} onSelect={goTo} />
        <div>
          <h2><span className="wheel-code">{code}</span> {t(code)}</h2>
          <p className="hint">{t(auto ? 'wheel_hint_auto' : 'wheel_hint')}</p>
          {/* Con el coche en el suelo: delanteras desde delante (volante girado), traseras desde detrás. */}
          {auto && <p className="hint">{t(code.startsWith('d') ? 'tread_from_front' : 'tread_from_behind')}</p>}
        </div>
      </div>
      <div className="captures pair">
        {views.map((view) => (auto && view === 'tread' ? (
          <Capture key={view} label={t('video_tread')} type="video" guide="tread" torch maxSeconds={TREAD_VIDEO_SECONDS}
            hint={t('record_hint_tread')} fileName="banda" slot={slots[photo(code, view)]} onFile={onTreadVideo} />
        ) : (
          <Capture key={view} label={t('photo_' + view)} type="image" guide={view} slot={slots[photo(code, view)]}
            onFile={(file) => upload(photo(code, view), '/tyres/' + code + '/' + view, file)} />
        )))}
      </div>
      <div className="depth-entry" role="group" aria-labelledby="depth-title">
        <div className="depth-head">
          <strong id="depth-title">{t('depth_mm')}</strong>
          {auto
            ? source === 'video_auto' && estimate && <span className="estimate-badge">{t('estimated_video')}</span>
            : <DictateButton busy={dictation === 'sending'} onAudio={onAudio} onError={setDictation} />}
        </div>
        <div className="zone-fields">
          {zones.map((key) => (
            <label key={key}>
              {t(key)}
              <input name={key} inputMode="decimal" autoComplete="off" value={values[key]} disabled={measuring}
                aria-invalid={values[key] !== '' && numbers[key] === null}
                className={below.includes(key) ? 'below' : undefined}
                onChange={(event) => { setValues({ ...values, [key]: event.target.value }); setSource('manual'); }} />
            </label>
          ))}
        </div>
        {/* Revisión automática: el desgaste de cada ranura pintado sobre el fotograma del vídeo (mientras no se corrijan los mm). */}
        {auto && source === 'video_auto' && estimate?.frame_url && (
          <TreadVideoWear code={code} overlay={estimate.overlay} frameUrl={estimate.frame_url} pattern={estimate.wear_pattern} />
        )}
        {/* Bajo el umbral, la foto del pie de rey ocupa el sitio de la ayuda para que la rueda siga cabiendo sin scroll. */}
        {below.length > 0 && !videoEvidence ? (
          <>
            <p className="sr-only" role="alert">{t('below_threshold', { zones: below.map((key) => t(key)).join(', '), mm: mm.format(threshold) })}</p>
            <div className="captures evidence">
              {below.map((key) => (
                <Capture key={key} label={t('photo_evidence', { zone: t(key), mm: mm.format(threshold) })} type="image" guide={null}
                  slot={slots[evidence(key)]} onFile={(file) => upload(evidence(key), '/tyres/' + code + '/evidence', file, { zone: ZONE[key] })} />
              ))}
            </div>
          </>
        ) : below.length > 0 ? (
          <p className="hint error-text" role="alert">
            {t('below_threshold_video', { zones: below.map((key) => t(key)).join(', '), mm: mm.format(threshold) })}
          </p>
        ) : (
          <p className={'hint' + (['error', 'silence'].includes(dictation) || twi ? ' error-text' : '')} role="status">
            {twi ? t('twi_at_surface') : hint}
          </p>
        )}
      </div>
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!ready || busy} onClick={() => save(numbers, source)}>{t('next')}</button>
      </BottomBar>
    </section>
  );
}
