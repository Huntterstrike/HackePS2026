import { useT } from '../../i18n';

// Semáforo de profundidad: el color sale de depth.status (ok, plan, replace, illegal).
export default function DepthBadge({ depth }) {
  const { t, lang } = useT();
  return (
    <span className={'depth ' + depth.status}>
      {new Intl.NumberFormat(lang, { maximumFractionDigits: 2 }).format(depth.min_mm)} mm · {t(depth.status)}
    </span>
  );
}
