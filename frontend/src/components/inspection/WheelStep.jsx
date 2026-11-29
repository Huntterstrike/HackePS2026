import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import { depthKeys, guideMode, say, setGuideMode } from '../../voice';
import BottomBar from '../common/BottomBar';
import Capture from './Capture';
import CarMap from './CarMap';
import DictateButton from './DictateButton';
import GrooveMeasure, { applyTyrePrior } from './GrooveMeasure';

// Dos capturas por rueda: el flanco (la rueda entera de frente) y la banda de rodadura. En la revisión con
// pie de rey, una foto de la banda; en la automática, una foto de cerca del testigo de cada ranura (la primera
// hace de foto de la banda). El técnico elige el modo en cada rueda.
const views = ['sidewall', 'tread'];
const CODES = ['di', 'dd', 'ti', 'td'];
const zones = ['inner_mm', 'center_mm', 'outer_mm'];
const ZONE = { inner_mm: 'inner', center_mm: 'center', outer_mm: 'outer' }; // nombre de la zona en el contrato
const AUTO_NEXT_SECONDS = 3;
const MAX_TRIES = 3; // dictados automáticos por rueda; luego, a mano
const GROOVES = 3; // interior, centro (si hay dos centrales, la que mejor se vea) y exterior

// Zona de cada ranura: la primera es el interior, la última el exterior y las del medio el centro.
const grooveZone = (n, count) => (n === 1 ? 'inner_mm' : n === count ? 'outer_mm' : 'center_mm');

// mm de las tres zonas con las ranuras medidas, ya con el prior de la rueda (el centro, la media de las del medio).
function zonesFromGrooves(readings, count) {
  const byZone = { inner_mm: [], center_mm: [], outer_mm: [] };
  for (const reading of applyTyrePrior(readings.filter((r) => r.groove <= count))) {
    if (reading?.depth_mm != null && reading.groove <= count) byZone[grooveZone(reading.groove, count)].push(reading.depth_mm);
  }
  return Object.fromEntries(zones.map((key) => [key, byZone[key].length
    ? Math.round((byZone[key].reduce((a, b) => a + b, 0) / byZone[key].length) * 10) / 10 : null]));
}

// Admite coma decimal («2,1»); null si no es una medida válida.
const parse = (text) => {
  const value = Number(String(text).trim().replace(',', '.'));
  return text !== '' && Number.isFinite(value) && value >= 0 && value <= 30 ? value : null;
};

// Paso de una rueda: las dos capturas, la profundidad y, si alguna zona queda bajo el umbral del cliente, la
// evidencia. Pie de rey: mm a mano o dictados y foto del pie de rey en esa ranura. Automática: una foto del
// testigo de cada ranura da sus mm (OpenCV, el testigo de 1,6 mm es la regla; las líneas se pueden mover) y
// esa foto hace de evidencia. `auto` es solo el modo con el que empieza la rueda: lo elige el técnico.
export default function WheelStep({ code, depth, threshold, slots, upload, dictate, save, busy, back, goTo, auto = false }) {
  const { t, lang } = useT();
  const [mode, setMode] = useState(depth?.source === 'photo_auto' || (auto && !depth) ? 'auto' : 'caliper');
  const [values, setValues] = useState(() => Object.fromEntries(zones.map((key) => [key, depth?.[key] ?? ''])));
  const [source, setSource] = useState(['caliper_audio', 'photo_auto'].includes(depth?.source) ? depth.source : 'manual');
  const [dictation, setDictation] = useState(''); // '' | 'sending' | 'error' | 'silence'
  const [grooves, setGrooves] = useState(() => (depth?.source === 'photo_auto' ? depth.estimate?.grooves ?? [] : []));
  const count = GROOVES;
  const [measuring, setMeasuring] = useState(0); // ranuras que se están midiendo
  const automatic = mode === 'auto';
  // Manos libres (semi-manual): con las dos fotos, «Habla ahora» y dicta; la voz lee lo oído y se pasa sola a la
  // siguiente rueda a los 3 s, salvo que se toque «Corregir» o se edite una medida.
  const [listen, setListen] = useState(false);
  const [countdown, setCountdown] = useState(null);
  const [guide, setGuide] = useState(guideMode); // 'voice' (manos libres) | 'manual'
  const [reading, setReading] = useState(false); // Daniel lee las medidas; la cuenta atrás empieza al terminar
  const tries = useRef(0);
  const autoNext = useRef(false); // sigue en pie pasar sola a la siguiente (lo cancela «Corregir» o editar)
  const stopAuto = () => { autoNext.current = false; setReading(false); setCountdown(null); };
  const hands = !automatic && guide === 'voice';
  const handsAuto = automatic && guide === 'voice'; // automática: la voz guía foto a foto (las líneas se revisan a la vista)
  const announced = useRef(false); // «Medido: …» una vez por rueda
  const greeted = useRef(false); // «Guía por voz activada» solo una vez, aunque se cambie de modo
  const firstPrompt = () => {
    const key = code === CODES[0] && !greeted.current ? 'guide_on' : 'photo_sidewall';
    greeted.current = true;
    return [key];
  };

  const taken = (key) => ['uploading', 'done'].includes(slots[key]?.state);
  const photo = (wheel, view) => 'tyre-' + wheel + '-' + view;
  // La foto de la primera ranura ocupa el sitio de la foto de la banda (el backend la guarda como tal).
  const grooveSlot = (n) => (n === 1 ? photo(code, 'tread') : 'groove-' + code + '-' + n);
  const evidence = (zone) => 'evidence-' + code + '-' + ZONE[zone];
  const numbers = Object.fromEntries(zones.map((key) => [key, parse(values[key])]));
  const measured = zones.every((key) => numbers[key] !== null);
  const below = zones.filter((key) => numbers[key] !== null && numbers[key] < threshold);
  const readings = grooves.filter((g) => g.groove <= count);
  const withPrior = applyTyrePrior(readings); // mm que cuentan: con el prior de la rueda
  const grooveDone = Array.from({ length: count }, (_, i) => readings.find((g) => g.groove === i + 1))
    .every((g) => g?.depth_mm != null && g.frame_path);
  // Con los mm de las fotos de las ranuras, el backend guarda cada foto como evidencia; si se corrigen a mano, foto del pie de rey.
  const photoEvidence = automatic && source === 'photo_auto';
  const ready = taken(photo(code, 'sidewall')) && taken(photo(code, 'tread')) && measured && !measuring
    && (!automatic || source !== 'photo_auto' || grooveDone)
    && (photoEvidence || below.every((key) => taken(evidence(key))));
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
    if (!sidewallTaken) say(firstPrompt(), lang);
    else say(['photo_tread'], lang);
  }, [hands, code, sidewallTaken, photosTaken]);

  // Automática: flanco, luego ranura interior, centro y exterior; con las tres medidas, lee los mm.
  // La primera ranura sin medir (la foto de la banda del pie de rey ocupa el hueco de la 1, pero no está medida);
  // la que se está subiendo cuenta como hecha, para pedir ya la siguiente.
  const nextGroove = Array.from({ length: count }, (_, i) => i + 1)
    .find((n) => !readings.some((g) => g.groove === n && g.depth_mm != null) && slots[grooveSlot(n)]?.state !== 'uploading');
  useEffect(() => {
    if (!handsAuto) return;
    if (!sidewallTaken) say(firstPrompt(), lang);
    else if (nextGroove) say(['groove_' + nextGroove], lang);
  }, [handsAuto, code, sidewallTaken, nextGroove]);
  useEffect(() => {
    if (!handsAuto || !grooveDone || measuring || !measured || announced.current) return;
    announced.current = true;
    const low = zones.filter((key) => numbers[key] < threshold);
    say(['measured', ...depthKeys(numbers), ...(low.length ? ['low', ...low.map((key) => ZONE[key]), 'low_auto'] : []), 'check_lines'], lang);
  }, [handsAuto, grooveDone, measuring, measured]);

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

  // Las zonas salen de las ranuras medidas; mientras falten, las que no tengan ranura se quedan vacías.
  function applyGrooves(next, total = count) {
    setGrooves(next);
    fill(zonesFromGrooves(next, total));
    setSource('photo_auto');
  }

  // Revisión automática: el backend mide la ranura en la foto (< 1 s) y devuelve los mm y las tres líneas.
  async function onGroovePhoto(n, file) {
    setMeasuring((value) => value + 1);
    const result = await upload(grooveSlot(n), '/tyres/' + code + '/groove-photo', file, { groove: n });
    setMeasuring((value) => value - 1);
    if (!result) { if (handsAuto) say(['groove_retry'], lang); return; } // el error ya se enseña arriba; se puede repetir la foto o escribir los mm
    announced.current = false; // una ranura nueva: se vuelve a leer al completar las tres
    setGrooves((current) => {
      const next = [...current.filter((g) => g.groove !== n), { ...result, groove: n, adjusted: false }]
        .sort((a, b) => a.groove - b.groove);
      fill(zonesFromGrooves(next, count));
      return next;
    });
    setSource('photo_auto');
  }

  // Al guardar en automático van también las ranuras (sus líneas y fotos) para la evidencia y el informe.
  function onSave() {
    if (source !== 'photo_auto') return save(numbers, source);
    return save(numbers, source, {
      grooves: withPrior.map(({ groove, depth_mm, raw_depth_mm, sigma_mm, confidence, lines, frame_path }) =>
        ({ groove, depth_mm, raw_depth_mm, sigma_mm, confidence, lines, frame_path })),
    });
  }

  let hint;
  if (automatic) {
    // Los mm de la foto son una estimación (ai/tyres/README.md): se pide confirmarlos con el pie de rey.
    hint = measuring ? t('groove_measuring')
      : source === 'photo_auto' && grooveDone ? t('groove_done') + ' ' + t('photo_estimate_note') : t('groove_hint');
  } else {
    hint = dictation === 'sending' ? t('transcribing') : dictation ? t('dictate_' + dictation)
      : listen ? t('dictate_listening') : t('dictate_hint');
  }
  const voiceToggle = (
    <button type="button" className={'voice-pill' + (guide === 'voice' ? ' on' : '')} aria-pressed={guide === 'voice'}
      onClick={() => { const next = guide === 'voice' ? 'manual' : 'voice'; setGuideMode(next); setGuide(next); setListen(false);
        stopAuto(); say([]); }}>
      <span aria-hidden="true">{guide === 'voice' ? '🔊' : '🔇'}</span>
      {t(guide === 'voice' ? 'guide_on_label' : 'guide_off_label')}
    </button>
  );
  const pickMode = (next) => {
    if (next === mode) return;
    // Cambio de modo a mitad de rueda: se corta lo que suena, la escucha y el paso automático a la siguiente;
    // la voz del modo nuevo dice qué foto toca (o «Habla ahora» si ya están las fotos).
    stopAuto();
    setListen(false);
    say([]);
    setMode(next);
    if (next === 'caliper' && source === 'photo_auto') setSource('manual'); // los mm quedan, ya escritos a mano
    if (next === 'auto' && grooves.length) applyGrooves(grooves);
  };

  return (
    <section className="panel">
      <div className="wheel-head">
        <CarMap progress={progress} onSelect={goTo} />
        <div>
          <h2><span className="wheel-code">{code}</span> {t(code)}</h2>
          <p className="hint">{t(automatic ? 'wheel_hint_auto' : 'wheel_hint')}</p>
        </div>
      </div>
      {/* El técnico elige en cada rueda cómo la mide. */}
      <div className="mode-switch" role="group" aria-label={t('mode_label')}>
        {[['caliper', 'mode_caliper'], ['auto', 'mode_auto']].map(([value, label]) => (
          <button key={value} type="button" className={mode === value ? '' : 'secondary'} aria-pressed={mode === value}
            onClick={() => pickMode(value)}>{t(label)}</button>
        ))}
      </div>
      {voiceToggle}
      {automatic ? (
        <>
          <div className="captures pair">
            <Capture label={t('photo_sidewall')} type="image" guide="sidewall" slot={slots[photo(code, 'sidewall')]}
              onFile={(file) => upload(photo(code, 'sidewall'), '/tyres/' + code + '/sidewall', file)} />
          </div>
          <div className="groove-head">
            <strong>{t('groove_title')}</strong>
          </div>
          {/* Siempre 3: interior, centro y exterior. Si hay dos ranuras centrales, la que mejor se vea. */}
          <p className="hint">{t('groove_center_hint')}</p>
          <div className="captures grooves">
            {Array.from({ length: count }, (_, i) => i + 1).map((n) => (
              <Capture key={n} label={t('groove_photo', { n, zone: t(grooveZone(n, count)) })} type="image" guide="tread"
                slot={slots[grooveSlot(n)]} onFile={(file) => onGroovePhoto(n, file)} />
            ))}
          </div>
          {readings.filter((g) => g.frame_url).map((reading) => (
            <GrooveMeasure key={reading.groove} reading={reading}
              label={t('groove_photo', { n: reading.groove, zone: t(grooveZone(reading.groove, count)) })}
              priorMm={withPrior.find((g) => g.groove === reading.groove && g.prior)?.depth_mm ?? null} />
          ))}
        </>
      ) : (
        <div className="captures pair">
          {views.map((view) => (
            <Capture key={view} label={t('photo_' + view)} type="image" guide={view} slot={slots[photo(code, view)]}
              onFile={(file) => upload(photo(code, view), '/tyres/' + code + '/' + view, file)} />
          ))}
        </div>
      )}
      <div className="depth-entry" role="group" aria-labelledby="depth-title">
        <div className="depth-head">
          <strong id="depth-title">{t('depth_mm')}</strong>
          {automatic
            ? source === 'photo_auto' && <span className="estimate-badge">{t('estimated_photo')}</span>
            : (
              <span className="dictate-tools">
                <DictateButton busy={dictation === 'sending'} onAudio={onAudio} autoStart={listen}
                  onError={(reason) => (reason === 'silence' ? retry('silence') : setDictation(reason))} />
              </span>
            )}
        </div>
        <div className="zone-fields">
          {zones.map((key) => (
            <label key={key}>
              {t(key)}
              <input name={key} inputMode="decimal" autoComplete="off" value={values[key]} disabled={measuring > 0}
                aria-invalid={values[key] !== '' && numbers[key] === null}
                className={below.includes(key) ? 'below' : undefined}
                onChange={(event) => { setValues({ ...values, [key]: event.target.value }); setSource('manual'); stopAuto(); }} />
            </label>
          ))}
        </div>
        {/* Bajo el umbral, la foto del pie de rey ocupa el sitio de la ayuda para que la rueda siga cabiendo sin scroll. */}
        {below.length > 0 && !photoEvidence ? (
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
            {t('below_threshold_photo', { zones: below.map((key) => t(key)).join(', '), mm: mm.format(threshold) })}
          </p>
        ) : countdown !== null || reading ? (
          <p className="auto-next" role="status">
            <span>{reading ? t('reading_back') : t('auto_next', { n: countdown })}</span>
            <button type="button" className="secondary" onClick={() => { stopAuto(); say([]); }}>{t('correct')}</button>
          </p>
        ) : (
          <p className={'hint' + (['error', 'silence', 'incomplete'].includes(dictation) ? ' error-text' : '')} role="status">{hint}</p>
        )}
      </div>
      <BottomBar>
        <button type="button" className="secondary" onClick={back}>{t('back')}</button>
        <button disabled={!ready || busy} onClick={() => { stopAuto(); onSave(); }}>{t('next')}</button>
      </BottomBar>
    </section>
  );
}
