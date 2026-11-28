// Foto del técnico o, si no tiene, sus iniciales.
export default function Avatar({ technician, size = 'small' }) {
  // Solo palabras que empiezan por letra: «Marta (recepción)» → «M», «Jordi Vidal» → «JV».
  const initials = technician.name.split(/\s+/).filter((word) => /^\p{L}/u.test(word)).map((word) => word[0])
    .slice(0, 2).join('').toUpperCase();
  return technician.picture
    ? <img className={'avatar ' + size} src={technician.picture} alt="" referrerPolicy="no-referrer" />
    : <span className={'avatar ' + size} aria-hidden="true">{initials}</span>;
}
