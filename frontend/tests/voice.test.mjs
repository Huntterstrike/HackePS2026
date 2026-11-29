import test from 'node:test';
import assert from 'node:assert/strict';
import { depthKeys, numberKeys } from '../src/voice.js';

test('numberKeys reads millimetres with one decimal', () => {
  assert.deepEqual(numberKeys(5.5), ['n5', 'comma', 'n5']);
  assert.deepEqual(numberKeys(4), ['n4']);
  assert.deepEqual(numberKeys(4.75), ['n4', 'comma', 'n8']);
  assert.deepEqual(numberKeys(1.96), ['n2']);
  assert.deepEqual(numberKeys(0.3), ['n0', 'comma', 'n3']);
  assert.deepEqual(numberKeys(42), ['n30']);
});

test('depthKeys names each zone before its value', () => {
  assert.deepEqual(depthKeys({ inner_mm: 5.5, center_mm: 4, outer_mm: 4.7 }),
    ['inner', 'n5', 'comma', 'n5', 'center', 'n4', 'outer', 'n4', 'comma', 'n7']);
});
