// Marcas para el alta de un coche que no está en la base de datos (las habituales en España).
export const BRANDS = [
  'Abarth', 'Alfa Romeo', 'Audi', 'BMW', 'BYD', 'Citroën', 'Cupra', 'Dacia', 'DS', 'Fiat', 'Ford', 'Honda',
  'Hyundai', 'Jaguar', 'Jeep', 'Kia', 'Land Rover', 'Lexus', 'Mazda', 'Mercedes-Benz', 'MG', 'Mini', 'Mitsubishi',
  'Nissan', 'Opel', 'Peugeot', 'Porsche', 'Renault', 'SEAT', 'Skoda', 'Smart', 'Subaru', 'Suzuki', 'Tesla', 'Toyota',
  'Volkswagen', 'Volvo',
];

// Colores (código que viaja a la API; el nombre sale de i18n: color_white…).
export const COLORS = ['white', 'black', 'grey', 'silver', 'blue', 'red', 'green', 'yellow', 'orange', 'brown', 'beige', 'other'];
export const LATEST_YEAR = new Date().getFullYear() + 1; // modelos del año que viene

const LETTERS = 'TRWAGMYFPDXBNJZSQVHLCKE';

// DNI (8 cifras + letra) o NIE (X/Y/Z + 7 cifras + letra) con la letra de control correcta.
export function validDni(value) {
  const match = value.toUpperCase().replace(/[\s-]/g, '').match(/^([XYZ]\d{7}|\d{8})([A-Z])$/);
  if (!match) return false;
  const number = Number(match[1].replace('X', '0').replace('Y', '1').replace('Z', '2'));
  return LETTERS[number % 23] === match[2];
}

// Fuera de España, cualquier documento: letras y cifras.
export const validDocument = (value) => /^[A-Z0-9]{5,20}$/.test(value.toUpperCase().replace(/[\s-]/g, ''));

if (import.meta.env?.DEV) {
  // Autocomprobación en desarrollo: DNI y NIE de ejemplo con la letra buena y con una mala.
  console.assert(validDni('12345678Z') && validDni('x1234567l') && !validDni('12345678A') && !validDni('1234567Z'), 'validDni');
}
