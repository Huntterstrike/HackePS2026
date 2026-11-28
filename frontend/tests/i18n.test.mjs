import test from 'node:test';
import assert from 'node:assert/strict';
import { dictionaries, translate } from '../src/i18n.js';
import { displayedDamage, formatDamage, localizedError, partName, reportRecommendation } from '../src/localizedCopy.js';

const catalan = (key, vars) => translate('ca', key, vars);
const english = (key, vars) => translate('en', key, vars);

test('Spanish, Catalan and English contain identical translation and interpolation keys', () => {
  const spanish = Object.keys(dictionaries.es).sort();
  const variables = (text) => [...text.matchAll(/\{(\w+)\}/g)].map(([, name]) => name).sort();
  for (const lang of ['ca', 'en']) {
    assert.deepEqual(Object.keys(dictionaries[lang]).sort(), spanish, lang);
    for (const key of spanish) {
      assert.deepEqual(variables(dictionaries[lang][key]), variables(dictionaries.es[key]), lang + '/' + key);
    }
  }
});

test('damage proposals and legacy detector text are shown in the selected language', () => {
  assert.equal(partName('rear_bumper', catalan), 'para-xocs posterior');
  assert.match(formatDamage({ type: 'scratch', part: 'rear_bumper', location: 'near_wheel_arch' }, catalan), /Ratllada.*para-xocs posterior.*pas de roda/);
  assert.equal(displayedDamage({ type: 'scratch', description: 'Rozadura para revisar.', status: 'pending' }, catalan), 'Ratllada per revisar.');
  assert.match(displayedDamage({ description_generated: true, description_type: 'dent', part: 'trunk', description: 'Abonyegadura', status: 'confirmed' }, english), /Dent on tailgate/);
  assert.equal(displayedDamage({ type: 'scratch', description: 'Text escrit al taller.', status: 'confirmed' }, english), 'Text escrit al taller.');
});

test('errors and report recommendations use the active language', () => {
  assert.match(localizedError({ code: 'unknown_technician' }, catalan), /targeta o el PIN/);
  assert.match(localizedError({}, english), /Try again/);
  const tyres = [{ code: 'di', depth: { status: 'illegal' } }, { code: 'dd', depth: { status: 'ok' } },
    { code: 'ti', depth: { status: 'ok' } }, { code: 'td', depth: { status: 'ok' } }];
  assert.match(reportRecommendation(tyres, catalan), /eix davanter.*mínim legal/);
  assert.match(reportRecommendation(tyres, english), /front tyres.*legal minimum/);
});
