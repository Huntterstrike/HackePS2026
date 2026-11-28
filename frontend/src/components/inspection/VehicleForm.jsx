import { useState } from 'react';
import { DEFAULT_COUNTRY, EU_SIGNS, countryName } from '../../countries';
import { useT } from '../../i18n';
import BottomBar from '../common/BottomBar';

// Solo la matrícula (y su país): marca, modelo e histórico salen de la base de datos de clientes.
export default function VehicleForm({ create, busy }) {
  const { t, lang } = useT();
  const [country, setCountry] = useState(DEFAULT_COUNTRY);
  // España primero y el resto por nombre en el idioma de la app.
  const options = Object.keys(EU_SIGNS)
    .map((iso) => [iso, countryName(iso, lang)])
    .sort(([a, nameA], [b, nameB]) => (a === DEFAULT_COUNTRY ? -1 : b === DEFAULT_COUNTRY ? 1 : nameA.localeCompare(nameB, lang)));

  function submit(event) {
    event.preventDefault();
    const plate = new FormData(event.currentTarget).get('plate').toUpperCase().replace(/[\s-]/g, '');
    create({ plate, country });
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
              maxLength={20} autoCapitalize="characters" autoComplete="off" pattern=".*\S.*" required />
          </span>
        </div>
      </div>
      <p className="hint">{country === DEFAULT_COUNTRY ? t('vehicle_hint') : t('plate_foreign', { country: countryName(country, lang) })}</p>
      <BottomBar><button disabled={busy}>{busy ? t('creating') : t('create')}</button></BottomBar>
    </form>
  );
}
