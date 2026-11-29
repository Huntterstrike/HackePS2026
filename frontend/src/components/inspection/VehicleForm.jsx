import { useState } from 'react';
import { DEFAULT_COUNTRY, EU_SIGNS, countryName } from '../../countries';
import { useT } from '../../i18n';
import { BRANDS, COLORS, LATEST_YEAR, validDni, validDocument } from '../../vehicles';
import BottomBar from '../common/BottomBar';

// Primero la matrícula (y su país). Después, la ficha del cliente y del coche: rellena con lo que ya hay si la
// matrícula está en la base de datos (para comprobarla de un vistazo y corregir), o vacía para darla de alta.
// mechanics: en recepción, la lista para asignar la entrada a un mecánico (null fuera de recepción).
export default function VehicleForm({ lookup, create, busy, mechanics = null }) {
  const { t, lang } = useT();
  const [country, setCountry] = useState(DEFAULT_COUNTRY);
  const [record, setRecord] = useState(null); // { plate, vehicle }: vehicle es la ficha guardada o null si es nueva
  const [dni, setDni] = useState('');
  const [mode, setMode] = useState('semi_manual'); // botón pulsado, para enseñar «Creando…» en ese
  const [km, setKm] = useState('');
  const spanish = country === DEFAULT_COUNTRY;
  const known = record?.vehicle;
  // Km de la última visita de esta matrícula: para comprobar de un vistazo el cuentakilómetros.
  const last = known?.last_visit;
  const lastKm = last ? new Intl.NumberFormat(lang).format(last.odometer_km) : '';
  const lastDate = last?.date ? new Date(last.date + 'T12:00:00').toLocaleDateString(lang) : '';
  const kmLow = Boolean(last) && km !== '' && Number(km) < last.odometer_km;
  // Preferencias de cambio que se ofrecen (mm); la guardada se añade si es otra.
  const thresholds = [2, 3, 4];
  const savedThreshold = known?.threshold_mm ?? null;
  // En una ficha conocida el DNI vacío mantiene el guardado.
  const dniOk = (known && dni === '') || (spanish ? validDni : validDocument)(dni);
  // España primero y el resto por nombre en el idioma de la app.
  const options = Object.keys(EU_SIGNS)
    .map((iso) => [iso, countryName(iso, lang)])
    .sort(([a, nameA], [b, nameB]) => (a === DEFAULT_COUNTRY ? -1 : b === DEFAULT_COUNTRY ? 1 : nameA.localeCompare(nameB, lang)));

  async function submit(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const plate = data.get('plate').toUpperCase().replace(/[\s-]/g, '');
    if (record?.plate === plate) {
      if (dniOk) {
        create({
          plate, country, owner_dni: dni.toUpperCase().replace(/[\s-]/g, '') || undefined, owner_email: data.get('owner_email').trim(),
          owner_name: data.get('owner_name').trim() || undefined, owner_phone: data.get('owner_phone').trim() || undefined,
          make: data.get('make') || undefined, model: data.get('model').trim() || undefined,
          color: data.get('color') || undefined, year: Number(data.get('year')) || undefined,
          odometer_km: data.get('odometer_km') === '' ? undefined : Number(data.get('odometer_km')),
          // Siempre se manda: vacío (null) = sin preferencia, el mínimo legal.
          threshold_mm: data.get('threshold_mm') ? Number(data.get('threshold_mm')) : null,
          assigned_to: data.get('assigned_to') || undefined,
          // Botón pulsado: semi-manual (foto de la banda + pie de rey) o automática (vídeo de la banda con la linterna).
          review_mode: (event.nativeEvent.submitter?.value ?? mode) === 'automatic' ? 'automatic' : 'semi_manual',
        });
      }
      return;
    }
    const vehicle = await lookup(plate); // la ficha, false si no está o null si ha fallado la consulta
    if (vehicle !== null) { setDni(''); setKm(''); setRecord({ plate, vehicle: vehicle || null }); }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h2>{t('vehicle')}</h2>
      <div className="fields">
        <div className="field">
          <label htmlFor="plate">{t('plate')}</label>
          {/* Con forma de matrícula europea: la franja azul (estrellas + distintivo) es el selector de país */}
          <span className="plate-field" data-country={country}>
            <span className="plate-eu">
              <svg viewBox="0 0 20 20" aria-hidden="true">
                {Array.from({ length: 12 }, (_, index) => (
                  <circle key={index} cx={10 + 7 * Math.cos((index * Math.PI) / 6)} cy={10 + 7 * Math.sin((index * Math.PI) / 6)} r="1.3" />
                ))}
              </svg>
              <span aria-hidden="true">{EU_SIGNS[country]}</span>
              <select aria-label={t('plate_country')} value={country} onChange={(event) => setCountry(event.target.value)}>
                {options.map(([iso, name]) => <option key={iso} value={iso}>{EU_SIGNS[iso]} · {name}</option>)}
              </select>
            </span>
            <input id="plate" name="plate" className="plate" placeholder={country === DEFAULT_COUNTRY ? '1234 ABC' : ''}
              maxLength={20} autoCapitalize="characters" autoComplete="off" pattern=".*\S.*" required
              onChange={() => setRecord(null)} />
          </span>
        </div>
        {record && (
          <div className="vehicle-record" key={record.plate}>
            <p className={'new-vehicle' + (known ? ' known' : '')} role="status">{t(known ? 'known_vehicle' : 'new_vehicle')}</p>
            <div className="field">
              <label htmlFor="owner_dni">{t(spanish ? 'owner_dni' : 'owner_document')}</label>
              <input id="owner_dni" name="owner_dni" value={dni} onChange={(event) => setDni(event.target.value)}
                autoCapitalize="characters" autoComplete="off" maxLength={20} required={!known}
                placeholder={known?.owner_dni_hint ?? (spanish ? '12345678Z' : '')}
                aria-invalid={dni !== '' && !dniOk} aria-describedby="dni-hint" />
              <p id="dni-hint" className={'hint' + (dni !== '' && !dniOk ? ' error-text' : '')}>
                {dni !== '' && !dniOk ? t(spanish ? 'dni_invalid' : 'document_invalid')
                  : known?.owner_dni_hint ? t('dni_saved', { hint: known.owner_dni_hint }) : t('dni_hint')}
              </p>
            </div>
            <div className="vehicle-pair">
              <div className="field">
                <label htmlFor="owner_name">{t('owner_name')}</label>
                <input id="owner_name" name="owner_name" autoComplete="off" maxLength={80}
                  defaultValue={known?.owner_name ?? ''} />
              </div>
              <div className="field">
                <label htmlFor="owner_phone">{t('owner_phone')}</label>
                <input id="owner_phone" name="owner_phone" type="tel" inputMode="tel" autoComplete="off"
                  maxLength={20} pattern="\+?[0-9][0-9 \(\)\-]{5,19}" placeholder="600 123 456"
                  defaultValue={known?.owner_phone ?? ''} />
              </div>
            </div>
            <div className="field">
              <label htmlFor="owner_email">{t('owner_email')}</label>
              <input id="owner_email" name="owner_email" type="email" inputMode="email" autoComplete="off"
                maxLength={120} required placeholder="nom@example.com" aria-describedby="email-hint"
                defaultValue={known?.owner_email ?? ''} />
              <p id="email-hint" className="hint">{t('email_hint')}</p>
            </div>
            <div className="vehicle-pair">
              <div className="field">
                <label htmlFor="make">{t('make')}</label>
                <select id="make" name="make" required={!known} defaultValue={known?.make ?? ''}>
                  <option value="" disabled>{t('choose_make')}</option>
                  {known?.make && !BRANDS.includes(known.make) && <option value={known.make}>{known.make}</option>}
                  {BRANDS.map((brand) => <option key={brand} value={brand}>{brand}</option>)}
                  <option value={t('other_make')}>{t('other_make')}</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="model">{t('model')}</label>
                <input id="model" name="model" autoComplete="off" maxLength={40} placeholder="León"
                  defaultValue={known?.model ?? ''} />
              </div>
            </div>
            <div className="vehicle-pair">
              <div className="field">
                <label htmlFor="color">{t('color')}</label>
                <select id="color" name="color" required={!known} defaultValue={known?.color ?? ''}>
                  <option value="" disabled>{t('choose_color')}</option>
                  {COLORS.map((color) => <option key={color} value={color}>{t('color_' + color)}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="year">{t('year')}</label>
                <input id="year" name="year" type="number" inputMode="numeric" min="1950" max={LATEST_YEAR}
                  required={!known} placeholder="2019" defaultValue={known?.year ?? ''} />
              </div>
            </div>
            <div className="field">
              <label htmlFor="odometer_km">{t('odometer')}</label>
              <input id="odometer_km" name="odometer_km" type="number" inputMode="numeric" min="0" max="2000000"
                value={km} onChange={(event) => setKm(event.target.value)} placeholder={last ? String(last.odometer_km) : '45000'}
                aria-describedby="odometer-hint" />
              <p id="odometer-hint" className={'hint' + (kmLow ? ' error-text' : '')}>
                {kmLow ? t('odometer_lower', { km: lastKm })
                  : last ? t('odometer_last', { km: lastKm, date: lastDate }) : t('odometer_hint')}
              </p>
            </div>
            <div className="field">
              <label htmlFor="threshold_mm">{t('threshold')}</label>
              <select id="threshold_mm" name="threshold_mm" aria-describedby="threshold-hint"
                defaultValue={savedThreshold === null ? '' : String(savedThreshold)}>
                <option value="">{t('threshold_legal')}</option>
                {savedThreshold !== null && !thresholds.includes(savedThreshold) && (
                  <option value={String(savedThreshold)}>{new Intl.NumberFormat(lang).format(savedThreshold)} mm</option>
                )}
                {thresholds.map((mm) => <option key={mm} value={String(mm)}>{mm} mm</option>)}
              </select>
              <p id="threshold-hint" className="hint">{t('threshold_hint')}</p>
            </div>
            {/* Recepción: un mecánico por tarjeta con su carga de hoy; el más libre viene recomendado y elegido. */}
            {mechanics && (
              <fieldset className="assign-field">
                <legend>{t('assign_to')}</legend>
                <div className="mechanic-list">
                  {mechanics.map((mechanic) => (
                    <label key={mechanic.id} className={'mechanic-card' + (mechanic.recommended ? ' recommended' : '')}>
                      <input type="radio" name="assigned_to" value={mechanic.id} defaultChecked={mechanic.recommended} required />
                      <span className="mechanic-name">
                        {mechanic.name}
                        {mechanic.recommended && <em className="recommended-tag">⭐ {t('recommended')}</em>}
                      </span>
                      <span className="mechanic-load" aria-hidden="true"><i style={{ width: Math.min(mechanic.busy ?? 0, 4) * 25 + '%' }} /></span>
                      <small>{t('mechanic_load', { busy: mechanic.busy ?? 0, done: mechanic.done ?? 0 })}</small>
                    </label>
                  ))}
                </div>
              </fieldset>
            )}
          </div>
        )}
      </div>
      {!record && <p className="hint">{spanish ? t('vehicle_hint') : t('plate_foreign', { country: countryName(country, lang) })}</p>}
      {record && <p className="hint">{t('review_mode_hint')}</p>}
      <BottomBar>
        {/* Tras los datos del cliente se elige la revisión; en recepción, a la vez que se asigna al mecánico. */}
        {record ? (
          <>
            <button name="review_mode" value="semi_manual" className="secondary" disabled={busy || !dniOk}
              onClick={() => setMode('semi_manual')}>
              {busy && mode === 'semi_manual' ? t('creating') : t(mechanics ? 'assign_semi_manual' : 'start_semi_manual')}
            </button>
            <button name="review_mode" value="automatic" disabled={busy || !dniOk} onClick={() => setMode('automatic')}>
              {busy && mode === 'automatic' ? t('creating') : t(mechanics ? 'assign_automatic' : 'start_automatic')}
            </button>
          </>
        ) : (
          <button disabled={busy}>{t('continue')}</button>
        )}
      </BottomBar>
    </form>
  );
}
