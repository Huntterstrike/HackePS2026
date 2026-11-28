import { useT } from '../../i18n';
import DepthBadge from '../common/DepthBadge';
import DepthMeter from '../common/DepthMeter';
import TreadHeatmap from './TreadHeatmap';

// Las cuatro ruedas del informe con su semáforo y el mapa de calor del desgaste de la banda.
export default function TyreList({ tyres }) {
  const { t } = useT();
  return (
    <>
      <h2>{t('tyres')}</h2>
      <div className="wheel-grid">
        {tyres.map((tyre) => (
          <article key={tyre.code} className="tile">
            <h3><span className="wheel-code">{tyre.code}</span> {t(tyre.code)}</h3>
            {tyre.depth && <><DepthBadge depth={tyre.depth} /><DepthMeter depth={tyre.depth} /></>}
            {tyre.depth && <TreadHeatmap code={tyre.code} depth={tyre.depth} photoUrl={tyre.tread_photo_url} />}
          </article>
        ))}
      </div>
    </>
  );
}
