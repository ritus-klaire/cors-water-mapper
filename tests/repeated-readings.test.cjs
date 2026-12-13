const test = require('node:test'), assert = require('node:assert/strict');
const { summarizeReadings } = require('../frontend/static/tank-geometry.js');
const fix = (lon, lat, accuracy = 5) => ({ lon, lat, accuracy, timestamp: 1000 });

test('median position ignores a single wild reading; spread and accuracy follow the worst reading', () => {
  const readings = [fix(79.4, 13.6), fix(79.4001, 13.6), fix(79.3999, 13.6), fix(79.4, 13.6001), fix(79.4, 13.5999)];
  const s = summarizeReadings(readings);
  assert.equal(s.n, 5);
  assert.ok(Math.abs(s.lon - 79.4) < 1e-9 && Math.abs(s.lat - 13.6) < 1e-9);
  assert.ok(Math.abs(s.device_accuracy - 5) < 1e-9);
  assert.ok(s.spread_m > 10 && s.spread_m < 12, String(s.spread_m));
  assert.ok(Math.abs(s.accuracy - Math.max(s.device_accuracy, 2 * s.spread_m)) < 1e-9);
  assert.equal(s.low_count, true);
});

test('a tight cluster keeps the device accuracy and reports a small spread', () => {
  const readings = Array.from({ length: 20 }, (_, i) => fix(79.4 + i * 1e-7, 13.6, 4));
  const s = summarizeReadings(readings);
  assert.equal(s.n, 20);
  assert.equal(s.low_count, false);
  assert.ok(s.spread_m > 0 && s.spread_m < 2, String(s.spread_m));
  assert.equal(s.accuracy, 4);
});

test('an even count averages the two middle values', () => {
  const s = summarizeReadings([fix(79.4, 13.6, 2), fix(79.4, 13.6, 6), fix(79.4001, 13.6, 2), fix(79.4001, 13.6, 6)]);
  assert.ok(Math.abs(s.device_accuracy - 4) < 1e-9);
  assert.ok(Math.abs(s.lon - 79.40005) < 1e-9);
});

test('no readings, or an invalid one, is rejected instead of guessed', () => {
  assert.throws(() => summarizeReadings([]), /no gps readings/i);
  assert.throws(() => summarizeReadings(undefined), /no gps readings/i);
  assert.throws(() => summarizeReadings([fix(79.4, 13.6), fix(181, 13.6)]));
  assert.throws(() => summarizeReadings([fix(79.4, 13.6), fix(79.4, 13.6, NaN)]));
  assert.throws(() => summarizeReadings([fix(79.4, 13.6), fix(79.4, 13.6, -1)]));
});

test('the stored timestamp is the newest reading', () => {
  const s = summarizeReadings([{ lon: 79.4, lat: 13.6, accuracy: 3, timestamp: 10 }, { lon: 79.4, lat: 13.6, accuracy: 3, timestamp: 99 }]);
  assert.equal(s.timestamp, 99);
});
