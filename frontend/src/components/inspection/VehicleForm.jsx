import { useState } from 'react';
import { DEFAULT_COUNTRY, EU_SIGNS, countryName } from '../../countries';
import { useT } from '../../i18n';
import { BRANDS, COLORS, LATEST_YEAR, validDni, validDocument } from '../../vehicles';
import BottomBar from '../common/BottomBar';

// Primero la matrícula (y su país): si está en la base de datos, marca, modelo e histórico salen de ahí.
// Si no, se dan de alta pidiendo el DNI y el correo del cliente y la marca, el color y el año del coche.
export default function VehicleForm({ lookup, create, busy }) {
  const { t, lang } = useT();
  const [country, setCountry] = useState(DEFAULT_COUNTRY);
  const [unknown, setUnknown] = useState(null); // matrícula que no está en la base de datos
  const [dni, setDni] = useState('');
  const spanish = country === DEFAULT_COUNTRY;
  const dniOk = (spanish ? validDni : validDocument)(dni);
  // España primero y el resto por nombre en el idioma de la app.
  const options = Object.keys(EU_SIGNS)
    .map((iso) => [iso, countryName(iso, lang)])
    .sort(([a, nameA], [b, nameB]) => (a === DEFAULT_COUNTRY ? -1 : b === DEFAULT_COUNTRY ? 1 : nameA.localeCompare(nameB, lang)));

  async function submit(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const plate = data.get('plate').toUpperCase().replace(/[\s-]/g, '');
    if (unknown === plate) {
      if (dniOk) {
        create({
          plate, country, owner_dni: dni.toUpperCase().replace(/[\s-]/g, ''), owner_email: data.get('owner_email').trim(),
          make: data.get('make'), color: data.get('color'), year: Number(data.get('year')),
        });
      }
      return;
    }
    const known = await lookup(plate); // true, false o null si ha fallado la consulta
    if (known) create({ plate, country });
    else if (known === false) setUnknown(plate);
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
              onChange={() => setUnknown(null)} />
          </span>
        </div>
        {unknown && (
          <>
            <p className="new-vehicle" role="status">{t('new_vehicle')}</p>
            <div className="field">
              <label htmlFor="owner_dni">{t(spanish ? 'owner_dni' : 'owner_document')}</label>
              <input id="owner_dni" name="owner_dni" value={dni} onChange={(event) => setDni(event.target.value)}
                autoCapitalize="characters" autoComplete="off" maxLength={20} required placeholder={spanish ? '12345678Z' : ''}
                aria-invalid={dni !== '' && !dniOk} aria-describedby="dni-hint" />
              <p id="dni-hint" className={'hint' + (dni !== '' && !dniOk ? ' error-text' : '')}>
                {dni !== '' && !dniOk ? t(spanish ? 'dni_invalid' : 'document_invalid') : t('dni_hint')}
              </p>
            </div>
            <div className="field">
              <label htmlFor="owner_email">{t('owner_email')}</label>
              <input id="owner_email" name="owner_email" type="email" inputMode="email" autoComplete="off"
                maxLength={120} required placeholder="cliente@correo.es" aria-describedby="email-hint" />
              <p id="email-hint" className="hint">{t('email_hint')}</p>
            </div>
            <div className="field">
              <label htmlFor="make">{t('make')}</label>
              <select id="make" name="make" required defaultValue="">
                <option value="" disabled>{t('choose_make')}</option>
                {BRANDS.map((brand) => <option key={brand} value={brand}>{brand}</option>)}
                <option value={t('other_make')}>{t('other_make')}</option>
              </select>
            </div>
            <div className="vehicle-pair">
              <div className="field">
                <label htmlFor="color">{t('color')}</label>
                <select id="color" name="color" required defaultValue="">
                  <option value="" disabled>{t('choose_color')}</option>
                  {COLORS.map((color) => <option key={color} value={color}>{t('color_' + color)}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="year">{t('year')}</label>
                <input id="year" name="year" type="number" inputMode="numeric" min="1950" max={LATEST_YEAR}
                  required placeholder="2019" />
              </div>
            </div>
          </>
        )}
      </div>
      {!unknown && <p className="hint">{spanish ? t('vehicle_hint') : t('plate_foreign', { country: countryName(country, lang) })}</p>}
      <BottomBar>
        <button disabled={busy || (unknown && !dniOk)}>{busy ? t('creating') : unknown ? t('create') : t('continue')}</button>
      </BottomBar>
    </form>
  );
}
