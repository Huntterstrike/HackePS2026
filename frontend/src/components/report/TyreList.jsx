import { useT } from '../../i18n';
import DepthBadge from '../common/DepthBadge';
import DepthMeter from '../common/DepthMeter';
import TreadHeatmap from './TreadHeatmap';

const FINDINGS = ['crack', 'cut', 'bulge', 'puncture', 'abrasion', 'other'];
const OLD_YEARS = 6; // a partir de aquí la goma envejece aunque quede dibujo
const ESTIMATED = { twi_photo: 'depth_estimated_photo', parallax: 'depth_estimated_video' };

// Las cuatro ruedas del informe con su semáforo, el mapa de calor del desgaste de la banda y lo que dice el
// flanco: medida, marca, fecha de fabricación (DOT) con la edad y, si el mecánico lo ha confirmado, el daño.
export default function TyreList({ tyres }) {
  const { t } = useT();
  return (
    <>
      <h2>{t('tyres')}</h2>
      <div className="wheel-grid">
        {tyres.map((tyre) => {
          const spec = tyre.spec ?? {};
          const size = (spec.raw_text ?? '').replace(/\s*DOT\s*\d{3,4}\s*$/i, '');
          const brand = [spec.brand, spec.model].filter(Boolean).join(' ');
          const dot = spec.dot?.week && spec.dot?.year ? spec.dot : null;
          const age = dot ? Math.floor(dot.age_years ?? new Date().getFullYear() - dot.year) : null;
          // El informe solo trae el flanco que ha confirmado el mecánico (backend: report_tyre).
          const sidewall = ['warning', 'damaged'].includes(tyre.sidewall_condition?.status) ? tyre.sidewall_condition : null;
          const findings = sidewall && ([...new Set((sidewall.findings ?? [])
            .map((item) => (FINDINGS.includes(item.type) ? item.type : 'other')))]
            .map((type) => t('finding_' + type)).join(', ') || t('finding_other'));
          return (
            <article key={tyre.code} id={'tyre-' + tyre.code} className="tile">
              <h3><span className="wheel-code">{tyre.code}</span> {t(tyre.code)}</h3>
              {(brand || size) && <p className="hint">{[brand, size].filter(Boolean).join(' · ')}</p>}
              {dot && <p className="hint">{t('tyre_made', { week: dot.week, year: dot.year, age })}</p>}
              {tyre.depth && <><DepthBadge depth={tyre.depth} /><DepthMeter depth={tyre.depth} /></>}
              {/* Sin pie de rey los mm son una estimación (foto del testigo o vídeo): el cliente lo tiene que saber. */}
              {ESTIMATED[tyre.depth?.estimate?.method] && <p className="hint">{t(ESTIMATED[tyre.depth.estimate.method])}</p>}
              {age !== null && age >= OLD_YEARS && <p className="tyre-note plan">{t('tyre_old')}</p>}
              {sidewall && (
                <p className={'tyre-note ' + (sidewall.status === 'damaged' ? 'bad' : 'plan')}>{t('sidewall_report', { findings })}</p>
              )}
              {tyre.depth && <TreadHeatmap code={tyre.code} depth={tyre.depth} photoUrl={tyre.tread_photo_url} />}
            </article>
          );
        })}
      </div>
    </>
  );
}
