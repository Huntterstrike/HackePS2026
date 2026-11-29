import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import { depthKeys, guideMode, say, setGuideMode } from '../../voice';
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
const AUTO_NEXT_SECONDS = 3;
const MAX_TRIES = 3; // dictados automáticos por rueda; luego, a mano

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
  // Manos libres (semi-manual): con las dos fotos, «Habla ahora» y dicta; la voz lee lo oído y se pasa sola a la
  // siguiente rueda a los 3 s, salvo que se toque «Corregir» o se edite una medida.
  const [listen, setListen] = useState(false);
  const [countdown, setCountdown] = useState(null);
  const [guide, setGuide] = useState(guideMode); // 'voice' (manos libres) | 'manual'
  const [reading, setReading] = useState(false); // Daniel lee las medidas; la cuenta atrás empieza al terminar
  const tries = useRef(0);
  const autoNext = useRef(false); // sigue en pie pasar sola a la siguiente (lo cancela «Corregir» o editar)
  const stopAuto = () => { autoNext.current = false; setReading(false); setCountdown(null); };
  const hands = !auto && guide === 'voice';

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
  const photosTaken = views.every((view) => taken(photo(code, view)));
  const empty = zones.every((key) => values[key] === '');
  const index = CODES.indexOf(code);
  const nextKey = index < CODES.length - 1 ? 'next_' + CODES[index + 1] : 'to_video';
  const mm = new Intl.NumberFormat(lang);
  const fill = (heard) => setValues(Object.fromEntries(zones.map((key) => [key, heard[key] == null ? '' : mm.format(heard[key])])));

  useEffect(() => {
    if (hands && photosTaken && empty && !dictation && tries.current < MAX_TRIES) setListen(true);
  }, [hands, photosTaken, empty, dictation]);

  // La voz dice qué toca: foto del flanco, luego la banda (y «Habla ahora» lo dice el dictado).
  const sidewallTaken = taken(photo(code, 'sidewall'));
  useEffect(() => {
    if (!hands || photosTaken) return;
    if (!sidewallTaken) say(code === CODES[0] ? ['guide_on'] : ['photo_sidewall'], lang);
    else say(['photo_tread'], lang);
  }, [hands, code, sidewallTaken, photosTaken]);

  useEffect(() => {
    if (countdown === null) return;
    if (countdown === 0) { setCountdown(null); if (ready && !busy) save(numbers, source); return; }
    const timer = setTimeout(() => setCountdown(countdown - 1), 1000);
    return () => clearTimeout(timer);
  }, [countdown]);

  // Sin voz clara o sin las tres medidas: «No te he entendido» y otra vez a la escucha (hasta MAX_TRIES).
  function retry(reason) {
    tries.current += 1;
    setListen(false);
    setDictation(reason);
    if (tries.current < MAX_TRIES) say(['repeat'], lang).then(() => setDictation(''));
  }

  async function onAudio(file) {
    setListen(false);
    tries.current += 1;
    setDictation('sending');
    try {
      const heard = await dictate(file);
      fill(heard);
      setSource('caliper_audio');
      setDictation('');
      const depth = Object.fromEntries(zones.map((key) => [key, heard[key] == null ? null : Number(heard[key])]));
      if (zones.some((key) => depth[key] === null)) { tries.current -= 1; retry('incomplete'); return; }
      navigator.vibrate?.([30, 60, 30]);
      const low = zones.filter((key) => depth[key] < threshold);
      // «Por debajo del límite: Interior. Haz una foto del pie de rey en esa ranura.» (la app pide esa foto)
      if (low.length) { say(['saved', ...depthKeys(depth), 'low', ...low.map((key) => ZONE[key]), 'low_photo'], lang); return; }
      if (!hands) return; // manual: se revisa y se toca «Siguiente»
      autoNext.current = true;
      setReading(true);
      await say(['saved', ...depthKeys(depth), nextKey], lang);
      if (!autoNext.current) return; // se tocó «Corregir» mientras leía
      setReading(false);
      setCountdown(AUTO_NEXT_SECONDS);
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
    hint = dictation === 'sending' ? t('transcribing') : dictation ? t('dictate_' + dictation)
      : listen ? t('dictate_listening') : t('dictate_hint');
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
            : (
              <span className="dictate-tools">
                <button type="button" className="voice-toggle" aria-pressed={guide === 'voice'}
                  aria-label={t(guide === 'voice' ? 'guide_to_manual' : 'guide_to_voice')} title={t(guide === 'voice' ? 'guide_to_manual' : 'guide_to_voice')}
                  onClick={() => { const next = guide === 'voice' ? 'manual' : 'voice'; setGuideMode(next); setGuide(next); setListen(false);
                    stopAuto(); say([]); }}>{guide === 'voice' ? '🔊' : '🔇'}</button>
                <DictateButton busy={dictation === 'sending'} onAudio={onAudio} autoStart={listen}
                  onError={(reason) => (reason === 'silence' ? retry('silence') : setDictation(reason))} />
              </span>
            )}
        </div>
        <div className="zone-fields">
          {zones.map((key) => (
            <label key={key}>
              {t(key)}
              <input name={key} inputMode="decimal" autoComplete="off" value={values[key]} disabled={measuring}
                aria-invalid={values[key] !== '' && numbers[key] === null}
                className={below.includes(key) ? 'below' : undefined}
                onChange={(event) => { setValues({ ...values, [key]: event.target.value }); setSource('manual'); stopAuto(); }} />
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
        ) : countdown !== null || reading ? (
          <p className="auto-next" role="status">
            <span>{reading ? t('reading_back') : t('auto_next', { n: countdown })}</span>
            <button type="button" className="secondary" onClick={() => { stopAuto(); say([]); }}>{t('correct')}</button>
          </p>
        ) : (
          <p className={'hint' + (['error', 'silence', 'incomplete'].includes(dictation) || twi ? ' error-text' : '')} role="status">
            {twi ? t('twi_at_surface') : hint}
          </p>
        )}
      </div>
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!ready || busy} onClick={() => { stopAuto(); save(numbers, source); }}>{t('next')}</button>
      </BottomBar>
    </section>
  );
}
