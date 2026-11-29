import { translate } from './i18n.js';

export const damagePartIds = [
  "front_bumper",
  "rear_bumper",
  "hood",
  "roof",
  "trunk",
  "windshield",
  "rear_window",
  "front_left_fender",
  "front_right_fender",
  "front_left_door",
  "front_right_door",
  "rear_left_door",
  "rear_right_door",
  "rear_left_quarter",
  "rear_right_quarter",
  "left_mirror",
  "right_mirror",
  "front_left_wheel",
  "front_right_wheel",
  "rear_left_wheel",
  "rear_right_wheel",
  "headlight_left",
  "headlight_right",
  "taillight_left",
  "taillight_right"
];
const knownParts = new Set(damagePartIds);
const damageTypes = new Set(['scratch', 'dent', 'crack', 'rim_scuff', 'broken_part', 'paint_chip']);
const locations = new Set(['near_wheel_arch', 'near_panel_edge', 'lower_area', 'upper_area', 'center']);

export function partName(part, t) {
  return knownParts.has(part) ? t('part_' + part) : t('damage_unknown_part');
}

export function formatDamage({ type, part, location }, t) {
  const kind = t('damage_type_' + (damageTypes.has(type) ? type : 'other'));
  const text = knownParts.has(part)
    ? t('damage_with_part', { kind, part: partName(part, t) })
    : t('damage_to_review', { kind });
  return text + (locations.has(location) ? ', ' + t('damage_location_' + location) : '') + '.';
}

function hasSavedModelDescription(damage) {
  const suggestion = damage.gemini_review;
  return damage.description_generated === undefined && suggestion?.decision === 'visible'
    && damage.description?.trim() === suggestion.description;
}

export function isGeneratedDamage(damage) {
  if (damage.description_generated || hasSavedModelDescription(damage) || !damage.description?.trim()) return true;
  if (damage.review_status === 'confirmed' || damage.status === 'confirmed' || damage.confirmed) return false;
  // Older detector results contain a fixed Spanish sentence instead of a metadata flag.
  const text = damage.description.trim();
  const kind = damage.type === 'rim_scuff' ? 'Rozadura'
    : translate('es', 'damage_type_' + (damageTypes.has(damage.type) ? damage.type : 'other'));
  return text === translate('es', 'damage_to_review', { kind }) + '.'
    || (knownParts.has(damage.part) && text === translate('es', 'damage_with_part', {
      kind, part: partName(damage.part, (key) => translate('es', key)),
    }) + '.');
}

export function damageTemplate(damage, suggestion = null) {
  const replacement = suggestion || (hasSavedModelDescription(damage) ? damage.gemini_review : null);
  return {
    type: replacement?.type || damage.description_type || damage.type,
    part: damage.part,
    location: replacement?.location || damage.description_location || damage.location,
  };
}

export function displayedDamage(damage, t) {
  return isGeneratedDamage(damage) ? formatDamage(damageTemplate(damage), t) : damage.description;
}

export function reportRecommendation(tyres, t) {
  const status = Object.fromEntries(tyres.map((wheel) => [wheel.code, wheel.depth?.status || 'unknown']));
  const front = [status.di, status.dd];
  const rear = [status.ti, status.td];
  const replace = (value) => ['replace', 'illegal'].includes(value);
  const chooseAxle = (matches) => front.some(matches) ? (rear.some(matches) ? 'all' : 'front') : rear.some(matches) ? 'rear' : null;
  const changed = chooseAxle(replace);
  const planned = changed ? null : chooseAxle((value) => value === 'plan');
  const key = changed ? 'report_replace_' + changed : planned ? 'report_plan_' + planned
    : [...front, ...rear].every((value) => value === 'ok') ? 'report_tyres_ok' : 'report_tyres_incomplete';
  const warning = Object.values(status).includes('illegal') ? ' (' + t('report_legal_warning') + ')' : '';
  return t(key) + warning;
}

const errorKeys = {
  authentication_required: 'error_session',
  invalid_token: 'error_session',
  login_required: 'error_session',
  unknown_technician: 'error_unknown_technician',
  other_workshop: 'error_other_workshop',
  reception_only: 'error_reception_only',
  pin_taken: 'error_pin_taken',
  card_taken: 'error_card_taken',
  technician_not_found: 'error_technician_not_found',
  invalid_dni: 'dni_invalid',
  invalid_dot: 'dot_invalid',
  inspection_not_found: 'error_not_found',
  report_not_found: 'error_not_found',
  invalid_request: 'error_invalid_request',
  missing_description: 'error_missing_description',
  inspection_incomplete: 'error_inspection_incomplete',
  video_upload: 'error_video_upload',
  video_upload_incomplete: 'error_video_upload',
  video_incomplete: 'error_video_upload',
  video_analysis_running: 'error_video_in_progress',
  invalid_media_type: 'error_media_type',
  tread_not_measured: 'error_tread_not_measured',
  tread_video_unavailable: 'error_tread_video_unavailable',
  video_too_large: 'error_tread_video_too_large',
};

export function localizedError(error, t, fallback = 'error_generic') {
  const code = error?.code;
  return t(Object.hasOwn(errorKeys, code) ? errorKeys[code] : fallback);
}
