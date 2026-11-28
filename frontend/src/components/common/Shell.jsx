import { languages, useT } from '../../i18n';

// Cabecera fija con selector de idioma, botón de tema y técnico identificado, común a todas las páginas.
export default function Shell({ children, lang, setLang, theme, setTheme, technician, logout }) {
  const { t } = useT();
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
          </div>
        </div>
        <div className="demo-label">
          <span>{t('demo')}</span>
          {technician && (
            <span className="session">
              {technician.name}
              <button className="link" onClick={logout}>{t('logout')}</button>
            </span>
          )}
        </div>
      </header>
      <main>{children}</main>
    </>
  );
}
