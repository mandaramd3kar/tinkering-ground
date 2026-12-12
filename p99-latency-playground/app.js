'use strict';

const REQUESTS = 100;
const NORMAL_MS = 50;
const SLOW_MS = 1000;
const TARGET_MS = 500;
const CHECKOUT = ['Cart', 'Pricing', 'Inventory', 'Fraud screening', 'Payment authorization'];
const fmt = new Intl.NumberFormat('en-US');

function p99(values) {
  return [...values].sort((a, b) => a - b)[Math.ceil(0.99 * values.length) - 1];
}

function simulate(count, spread) {
  if (!Number.isInteger(count) || count < 2 || count > 5) {
    throw new RangeError('Choose between two and five services.');
  }
  const rows = Array.from({ length: REQUESTS }, (_, i) => {
    const id = i + 1;
    const calls = Array.from({ length: count }, (_, step) => {
      const slowId = spread ? REQUESTS - step : REQUESTS;
      return id === slowId ? SLOW_MS : NORMAL_MS;
    });
    return { id, calls, total: calls.reduce((sum, ms) => sum + ms, 0) };
  });
  const totals = rows.map(row => row.total);
  return {
    rows,
    serviceP99: Array.from({ length: count }, (_, i) => p99(rows.map(row => row.calls[i]))),
    pathP99: p99(totals),
    max: Math.max(...totals),
    misses: totals.filter(value => value > TARGET_MS).length,
  };
}

function card(result, spread, count) {
  const title = spread ? 'Different requests' : 'Same request';
  const names = count === 5 ? CHECKOUT : Array.from({length: count}, (_, i) => 'Service ' + (i + 1));
  const headers = names.map(name => '<th scope="col">' + name + '</th>').join('');
  const rows = result.rows.slice(-count).map(row =>
    '<tr><th scope="row">#' + row.id + '</th>' +
    row.calls.map(ms => '<td' + (ms === SLOW_MS ? ' class="slow"' : '') + '>' + fmt.format(ms) + '</td>').join('') +
    '<td class="' + (row.total > TARGET_MS ? 'miss' : '') + '">' + fmt.format(row.total) + '</td></tr>'
  ).join('');
  return '<section class="card"><h2>' + title + '</h2>' +
    '<p class="metric"><strong>' + fmt.format(result.pathP99) + ' ms</strong> end-to-end p99</p>' +
    '<p>' + result.misses + ' of 100 over 500 ms · Worst: ' + fmt.format(result.max) + ' ms</p>' +
    '<p>Each service has a <strong>' + fmt.format(result.serviceP99[0]) + ' ms p99</strong>.</p>' +
    '<div class="table-wrap" tabindex="0" role="region" aria-label="' + title + ' request timings"><table>' +
    '<caption>Last ' + count + ' requests, in ms. Earlier calls all took 50 ms per service.</caption>' +
    '<thead><tr><th scope="col">Request</th>' + headers + '<th scope="col">Total</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table></div></section>';
}

function mount(doc) {
  const select = doc.querySelector('#steps');
  const output = doc.querySelector('#results');
  const path = doc.querySelector('#path');
  function render() {
    const count = Number(select.value);
    path.textContent = count === 5
      ? CHECKOUT.join(' → ')
      : count + ' services, each called once in sequence';
    output.innerHTML = card(simulate(count, false), false, count) + card(simulate(count, true), true, count);
  }
  select.addEventListener('change', render);
  render();
}

if (typeof module !== 'undefined') module.exports = { p99, simulate, mount };
if (typeof document !== 'undefined') mount(document);
