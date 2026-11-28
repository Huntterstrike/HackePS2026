// Países de la UE: código ISO (lo que viaja a la API) → distintivo de la matrícula (lo que se ve en la franja azul).
export const EU_SIGNS = {
  ES: 'E', AT: 'A', BE: 'B', BG: 'BG', CY: 'CY', CZ: 'CZ', DE: 'D', DK: 'DK', EE: 'EST', FI: 'FIN',
  FR: 'F', GR: 'GR', HR: 'HR', HU: 'H', IE: 'IRL', IT: 'I', LT: 'LT', LU: 'L', LV: 'LV', MT: 'M',
  NL: 'NL', PL: 'PL', PT: 'P', RO: 'RO', SE: 'S', SI: 'SLO', SK: 'SK',
};
export const DEFAULT_COUNTRY = 'ES';

// Nombre del país en el idioma de la app; los da el propio navegador, sin tabla de traducciones.
export function countryName(iso, lang) {
  try {
    return new Intl.DisplayNames([lang], { type: 'region' }).of(iso);
  } catch {
    return iso;
  }
}
