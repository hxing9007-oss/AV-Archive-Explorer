const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { runInNewContext } = require('node:vm');
const { test } = require('node:test');
const assert = require('node:assert/strict');

const context = { window: {}, matchMedia: () => ({ matches: true }) };
runInNewContext(readFileSync(join(__dirname, '../static/cinema-rail.js'), 'utf8'), context);
const { retainedIndex } = context.window.CinemaRail;
const actors = (...ids) => ids.map(id => ({ id }));

test('removing the focused actor keeps the slot, or chooses the previous slot at the end', () => {
    assert.equal(retainedIndex(actors(1, 2, 4, 5), 3, 2), 2);
    assert.equal(retainedIndex(actors(1, 2, 3, 4), 5, 4), 3);
    assert.equal(retainedIndex([], 1, 0), 0);
});

test('removing another actor preserves the focused identity even if its index shifts', () => {
    assert.equal(retainedIndex(actors(1, 3, 4), 3, 2), 1);
    assert.equal(retainedIndex(actors(1, 2, 3), 3, 2), 2);
});
