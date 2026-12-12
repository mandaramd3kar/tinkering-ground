const test = require('node:test');
const assert = require('node:assert/strict');
const { simulate, mount } = require('./app');

test('nearest-rank results, maxima, and target misses', () => {
  const examples = {
    2: [[100, 2000, 1], [1050, 1050, 2]],
    3: [[150, 3000, 1], [1100, 1100, 3]],
    4: [[200, 4000, 1], [1150, 1150, 4]],
    5: [[250, 5000, 1], [1200, 1200, 5]],
  };
  for (const [steps, expected] of Object.entries(examples)) {
    [false, true].forEach((spread, index) => {
      const count = Number(steps);
      const run = simulate(count, spread);
      assert.deepEqual([run.pathP99, run.max, run.misses], expected[index]);
      assert.deepEqual(run.serviceP99, Array(count).fill(50));
      assert.equal(run.rows.length, 100);
      for (let i = 0; i < count; i++) {
        assert.equal(run.rows.filter(row => row.calls[i] === 1000).length, 1);
        assert.equal(run.rows.filter(row => row.calls[i] === 50).length, 99);
      }
    });
  }
});

test('changing the selector updates both displayed comparisons', () => {
  let change;
  const nodes = {
    '#steps': { value: '2', addEventListener(name, fn) {
      assert.equal(name, 'change');
      change = fn;
    }},
    '#results': { innerHTML: '' },
    '#path': { textContent: '' },
  };
  mount({ querySelector: key => nodes[key] });
  assert.match(nodes['#results'].innerHTML, /100 ms<\/strong> end-to-end p99/);
  assert.match(nodes['#results'].innerHTML, /1,050 ms<\/strong> end-to-end p99/);
  nodes['#steps'].value = '5';
  change();
  assert.match(nodes['#path'].textContent, /Cart.*Payment authorization/);
  assert.match(nodes['#results'].innerHTML, /250 ms<\/strong> end-to-end p99/);
  assert.match(nodes['#results'].innerHTML, /1,200 ms<\/strong> end-to-end p99/);
  assert.match(nodes['#results'].innerHTML, /5 of 100 over 500 ms/);
});
