const test = require('node:test');
const assert = require('node:assert/strict');
const { sampleSlowRequests, simulate, mount } = require('./app');

function draws(...values) {
  return () => values.shift();
}

test('samples two distinct request IDs, including across wraparound', () => {
  assert.deepEqual(sampleSlowRequests(draws(0.12, 0.30)), [13, 43]);
  assert.deepEqual(sampleSlowRequests(draws(0.99, 0)), [100, 1]);
});

test('request placement changes path p99 but preserves both service distributions', () => {
  for (const ids of [[13, 43], [100, 1], [42, 81]]) {
    for (const spread of [false, true]) {
      const run = simulate(ids, spread);
      assert.deepEqual(run.serviceP99, [50, 50]);
      assert.equal(run.rows.length, 100);
      assert.deepEqual(run.rows.filter(row => row.calls[0] === 1000).map(row => row.id), [ids[0]]);
      assert.deepEqual(run.rows.filter(row => row.calls[1] === 1000).map(row => row.id), [ids[spread ? 1 : 0]]);
      assert.deepEqual([run.pathP99, run.max, run.misses], spread ? [1050, 1050, 2] : [100, 2000, 1]);
    }
  }
});

test('renders the sampled IDs in both comparisons without a selector', () => {
  const results = { innerHTML: '' };
  mount({ querySelector: selector => {
    assert.equal(selector, '#results');
    return results;
  } }, draws(0.12, 0.30));
  assert.equal((results.innerHTML.match(/#13/g) || []).length, 2);
  assert.equal((results.innerHTML.match(/#43/g) || []).length, 2);
  assert.match(results.innerHTML, /100 ms<\/strong> end-to-end p99/);
  assert.match(results.innerHTML, /1,050 ms<\/strong> end-to-end p99/);
});
