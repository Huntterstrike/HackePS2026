import { useState } from 'react';
import { languages, useT } from '../../i18n';
import Avatar from './Avatar';
import TechnicianCard from './TechnicianCard';

// Cabecera fija con idioma, tema y la foto del técnico (abre su tarjeta técnica), común a todas las páginas.
export default function Shell({ children, lang, setLang, theme, setTheme, technician, logout }) {
  const { t } = useT();
  const [card, setCard] = useState(false);
  const dark = theme === 'dark';
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="wordmark" href="/">Rodi<span>Vision</span></a>
          <div className="toolbar">
            <select aria-label={t('language')} value={lang} onChange={(event) => setLang(event.target.value)}>
              {Object.entries(languages).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
            </select>
            <button className="icon" aria-label={t(dark ? 'theme_light' : 'theme_dark')}
              onClick={() => setTheme(dark ? 'light' : 'dark')}>{dark ? '☀' : '☾'}</button>
            {technician && (
              <button className="user-button" aria-label={t('card_open', { name: technician.name })} onClick={() => setCard(true)}>
                <Avatar technician={technician} />
              </button>
            )}
          </div>
        </div>
        {import.meta.env.MODE === 'mock' && <p className="demo-label">{t('demo')}</p>}
      </header>
      {card && technician && (
        <TechnicianCard technician={technician} onClose={() => setCard(false)} logout={() => { setCard(false); logout(); }} />
      )}
      <main>{children}</main>
    </>
  );
}
