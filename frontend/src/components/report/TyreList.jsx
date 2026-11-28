import { useT } from '../../i18n';
import DepthBadge from '../common/DepthBadge';

// Las cuatro ruedas del informe con su semáforo.
export default function TyreList({ tyres }) {
  const { t } = useT();
  return (
    <>
      <h2>{t('tyres')}</h2>
      <div className="wheel-grid">
        {tyres.map((tyre) => (
          <article key={tyre.code} className="tile">
            <h3><span className="wheel-code">{tyre.code}</span> {t(tyre.code)}</h3>
            <DepthBadge depth={tyre.depth} />
          </article>
        ))}
      </div>
    </>
  );
}
