const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');
const { test } = require('node:test');
const assert = require('node:assert/strict');

const context = { window: {}, matchMedia: () => ({ matches: false }) };
runInNewContext(readFileSync(join(__dirname, '../static/cinema-player.js'), 'utf8'), context);
const { completedByPosition, nextInQueue } = context.window.CinemaPlayer;

test('an early exit completes the work only after sufficient playback near the end', () => {
    assert.equal(completedByPosition(95, 100, 15, false), true);
    assert.equal(completedByPosition(94, 100, 95, false), false);
    assert.equal(completedByPosition(100, 100, 0, false), false);
    assert.equal(completedByPosition(100, 100, 25, true), false);
    assert.equal(completedByPosition(100, Infinity, 25, false), false);
});

test('a screening continues from the selected work and ends without wrapping', () => {
    const items = ['DEMO-001', 'DEMO-002', 'DEMO-003'].map(code => ({ code }));
    assert.equal(nextInQueue(items, 'DEMO-002'), items[2]);
    assert.equal(nextInQueue(items, 'DEMO-003'), null);
    assert.equal(nextInQueue(items, 'missing'), null);
});
