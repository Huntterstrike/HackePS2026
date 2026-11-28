import { useState } from 'react';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';
import Capture from './Capture';
import CarMap from './CarMap';
import DictateButton from './DictateButton';

// Dos fotos por rueda: flanco (la rueda entera de frente) y banda (la banda de rodadura).
const views = ['sidewall', 'tread'];
const CODES = ['di', 'dd', 'ti', 'td'];
const zones = ['inner_mm', 'center_mm', 'outer_mm'];
const ZONE = { inner_mm: 'inner', center_mm: 'center', outer_mm: 'outer' }; // nombre de la zona en el contrato

// Admite coma decimal («2,1»); null si no es una medida válida.
const parse = (text) => {
  const value = Number(String(text).trim().replace(',', '.'));
  return text !== '' && Number.isFinite(value) && value >= 0 && value <= 30 ? value : null;
};

// Paso de una rueda: las dos fotos, la profundidad con el pie de rey (a mano o dictada) y, si alguna
// zona queda bajo el umbral del cliente, la foto del pie de rey en esa ranura como evidencia.
export default function WheelStep({ code, depth, threshold, slots, upload, dictate, save, busy, back, goTo }) {
  const { t, lang } = useT();
  const [values, setValues] = useState(() => Object.fromEntries(zones.map((key) => [key, depth?.[key] ?? ''])));
  const [source, setSource] = useState(depth?.source === 'caliper_audio' ? 'caliper_audio' : 'manual');
  const [dictation, setDictation] = useState(''); // '' | 'sending' | 'error' | 'silence'

  const taken = (key) => ['uploading', 'done'].includes(slots[key]?.state);
  const photo = (wheel, view) => 'tyre-' + wheel + '-' + view;
  const evidence = (zone) => 'evidence-' + code + '-' + ZONE[zone];
  const numbers = Object.fromEntries(zones.map((key) => [key, parse(values[key])]));
  const measured = zones.every((key) => numbers[key] !== null);
  const below = zones.filter((key) => numbers[key] !== null && numbers[key] < threshold);
  const ready = views.every((view) => taken(photo(code, view))) && measured && below.every((key) => taken(evidence(key)));
  // Avance de las 4 ruedas: hecha cuando tiene sus dos fotos.
  const progress = Object.fromEntries(CODES.map((wheel) => [wheel,
    wheel === code ? 'current' : views.every((view) => taken(photo(wheel, view))) ? 'done' : 'pending']));
  const mm = new Intl.NumberFormat(lang);

  async function onAudio(file) {
    setDictation('sending');
    try {
      const heard = await dictate(file);
      setValues(Object.fromEntries(zones.map((key) => [key, heard[key] == null ? '' : mm.format(heard[key])])));
      setSource('caliper_audio');
      setDictation('');
    } catch {
      setDictation('error');
    }
  }

  return (
    <section className="panel">
      <div className="wheel-head">
        <CarMap progress={progress} onSelect={goTo} />
        <div>
          <h2><span className="wheel-code">{code}</span> {t(code)}</h2>
          <p className="hint">{t('wheel_hint')}</p>
        </div>
      </div>
      <div className="captures pair">
        {views.map((view) => (
          <Capture key={view} label={t('photo_' + view)} type="image" guide={view} slot={slots[photo(code, view)]}
            onFile={(file) => upload(photo(code, view), '/tyres/' + code + '/' + view, file)} />
        ))}
      </div>
      <div className="depth-entry" role="group" aria-labelledby="depth-title">
        <div className="depth-head">
          <strong id="depth-title">{t('depth_mm')}</strong>
          <DictateButton busy={dictation === 'sending'} onAudio={onAudio} onError={setDictation} />
        </div>
        <div className="zone-fields">
          {zones.map((key) => (
            <label key={key}>
              {t(key)}
              <input name={key} inputMode="decimal" autoComplete="off" value={values[key]}
                aria-invalid={values[key] !== '' && numbers[key] === null}
                className={below.includes(key) ? 'below' : undefined}
                onChange={(event) => { setValues({ ...values, [key]: event.target.value }); setSource('manual'); }} />
            </label>
          ))}
        </div>
        {/* Bajo el umbral, la foto del pie de rey ocupa el sitio de la ayuda para que la rueda siga cabiendo sin scroll. */}
        {below.length > 0 ? (
          <>
            <p className="sr-only" role="alert">{t('below_threshold', { zones: below.map((key) => t(key)).join(', '), mm: mm.format(threshold) })}</p>
            <div className="captures evidence">
              {below.map((key) => (
                <Capture key={key} label={t('photo_evidence', { zone: t(key), mm: mm.format(threshold) })} type="image" guide="tread"
                  slot={slots[evidence(key)]} onFile={(file) => upload(evidence(key), '/tyres/' + code + '/evidence', file, { zone: ZONE[key] })} />
              ))}
            </div>
          </>
        ) : (
          <p className={'hint' + (['error', 'silence'].includes(dictation) ? ' error-text' : '')} role="status">
            {dictation === 'sending' ? t('transcribing') : dictation ? t('dictate_' + dictation) : t('dictate_hint')}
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
