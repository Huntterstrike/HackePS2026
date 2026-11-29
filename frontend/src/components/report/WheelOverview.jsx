import { useT } from '../../i18n';
import CarMap from '../inspection/CarMap';

// Las cuatro ruedas colocadas como en el coche visto desde arriba (el frontal arriba), cada una con los mm de su
// zona más gastada y su semáforo, como en el correo del informe. Cada una lleva a su detalle más abajo.
const CODES = ['di', 'dd', 'ti', 'td'];

export default function WheelOverview({ tyres }) {
  const { t, lang } = useT();
  const byCode = Object.fromEntries(tyres.map((tyre) => [tyre.code, tyre]));
  const status = (code) => byCode[code]?.depth?.status ?? 'unknown';
  const mm = new Intl.NumberFormat(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return (
    <nav className="wheel-overview" aria-label={t('report_wheels')}>
      <CarMap className="carmap wheel-overview-car" status={Object.fromEntries(CODES.map((code) => [code, status(code)]))} />
      {CODES.map((code) => {
        const depth = byCode[code]?.depth;
        return (
          <a key={code} href={'#tyre-' + code} className={'wheel-chip ' + status(code)} style={{ gridArea: code }}>
            <span className="wheel-chip-name">{t(code)}</span>
            <span className="wheel-chip-mm">{depth ? <>{mm.format(depth.min_mm)}<small> mm</small></> : '—'}</span>
            <span className="wheel-chip-status">{depth ? t(depth.status) : t('tyre_not_measured')}</span>
          </a>
        );
      })}
    </nav>
  );
}
