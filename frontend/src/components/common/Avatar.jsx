// Foto del técnico o, si no tiene, sus iniciales.
export default function Avatar({ technician, size = 'small' }) {
  const initials = technician.name.split(/\s+/).map((word) => word[0]).slice(0, 2).join('').toUpperCase();
  return technician.picture
    ? <img className={'avatar ' + size} src={technician.picture} alt="" referrerPolicy="no-referrer" />
    : <span className={'avatar ' + size} aria-hidden="true">{initials}</span>;
}
