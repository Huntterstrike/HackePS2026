import test from 'node:test';
import assert from 'node:assert/strict';
import { guessable, randomPin } from '../src/pin.js';

test('randomPin gives 6 digits and never an easy one', () => {
  for (let i = 0; i < 2000; i += 1) {
    const pin = randomPin();
    assert.match(pin, /^[0-9]{6}$/);
    assert.equal(guessable(pin), false);
  }
});

test('guessable spots repeated and consecutive digits', () => {
  for (const pin of ['111111', '123456', '654321', '000000', '456789']) assert.equal(guessable(pin), true, pin);
  for (const pin of ['135790', '112233', '908172']) assert.equal(guessable(pin), false, pin);
});
