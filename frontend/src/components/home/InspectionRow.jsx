import { useT } from '../../i18n';
import PlateBadge from '../common/PlateBadge';

// Una inspección de hoy: matrícula, coche, hora y estado. Confirmada, abre su informe; si no, la retoma.
// En recepción se ve el mecánico asignado y las que aún no están terminadas no se abren (las hace el mecánico).
export default function InspectionRow({ item, onResume, reception = false }) {
  const { t, lang } = useT();
  const fresh = item.received && item.status === 'draft'; // registrada por recepción y aún sin terminar
  const content = (
    <>
      <PlateBadge plate={item.plate} country={item.country} />
      <span className="row-main">
        <strong>{item.make ? [item.make, item.model].filter(Boolean).join(' ') : t('unknown_vehicle')}</strong>
        <small>
          {new Date(item.created_at).toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' })}
          {reception && item.technician?.name && <> · {t('assigned_to_short', { name: item.technician.name })}</>}
        </small>
      </span>
      <span className={'status-chip ' + (fresh ? 'assigned' : item.status)}>{t(fresh ? 'status_assigned' : 'status_' + item.status)}</span>
    </>
  );
  // Completada: abre su informe interactivo (coche 3D, daños, desgaste). Si no, retoma la inspección donde se dejó.
  return item.report_url
    ? <a className="inspection-row" href={item.report_url} aria-label={t('view_report') + ' ' + item.plate}>{content}</a>
    : reception ? <div className="inspection-row">{content}</div>
    : <button type="button" className="inspection-row" onClick={onResume} aria-label={t('resume_inspection') + ' ' + item.plate}>{content}</button>;
}
