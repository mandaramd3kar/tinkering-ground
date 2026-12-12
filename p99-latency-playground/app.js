'use strict';

const REQUESTS = 100;
const NORMAL_MS = 50;
const SLOW_MS = 1000;
const TARGET_MS = 500;
const fmt = new Intl.NumberFormat('en-US');

function p99(values) {
  return [...values].sort((a, b) => a - b)[Math.ceil(0.99 * values.length) - 1];
}

function sampleSlowRequests(random = Math.random) {
  const first = Math.floor(random() * REQUESTS) + 1;
  const offset = Math.floor(random() * (REQUESTS - 1)) + 1;
  return [first, ((first - 1 + offset) % REQUESTS) + 1];
}

function simulate([first, second], spread) {
  const slowIds = [first, spread ? second : first];
  const rows = Array.from({ length: REQUESTS }, (_, i) => {
    const id = i + 1;
    const calls = slowIds.map(slowId => id === slowId ? SLOW_MS : NORMAL_MS);
    return { id, calls, total: calls.reduce((sum, ms) => sum + ms, 0) };
  });
  const totals = rows.map(row => row.total);
  return {
    rows,
    serviceP99: [0, 1].map(i => p99(rows.map(row => row.calls[i]))),
    pathP99: p99(totals),
    max: Math.max(...totals),
    misses: totals.filter(value => value > TARGET_MS).length,
  };
}

function card(result, spread, sampledIds) {
  const title = spread ? 'Different requests' : 'Same request';
  const rows = result.rows.filter(row => sampledIds.includes(row.id)).map(row =>
    '<tr><th scope="row">#' + row.id + '</th>' +
    row.calls.map(ms => '<td' + (ms === SLOW_MS ? ' class="slow"' : '') + '>' + fmt.format(ms) + '</td>').join('') +
    '<td class="' + (row.total > TARGET_MS ? 'miss' : '') + '">' + fmt.format(row.total) + '</td></tr>'
  ).join('');
  return '<section class="card"><h2>' + title + '</h2>' +
    '<p class="metric"><strong>' + fmt.format(result.pathP99) + ' ms</strong> end-to-end p99</p>' +
    '<p>' + result.misses + ' of 100 over 500 ms · Worst: ' + fmt.format(result.max) + ' ms</p>' +
    '<p>Each service has a <strong>' + fmt.format(result.serviceP99[0]) + ' ms p99</strong>.</p>' +
    '<div class="table-wrap" tabindex="0" role="region" aria-label="' + title + ' request timings"><table>' +
    '<caption>Sampled request IDs, in ms. All other calls took 50 ms per service.</caption>' +
    '<thead><tr><th scope="col">Request</th><th scope="col">Service A</th><th scope="col">Service B</th><th scope="col">Total</th></tr></thead>' +
    '<tbody>' + rows + '</tbody></table></div></section>';
}

function mount(doc, random = Math.random) {
  const sampledIds = sampleSlowRequests(random);
  const output = doc.querySelector('#results');
  output.innerHTML = card(simulate(sampledIds, false), false, sampledIds) +
    card(simulate(sampledIds, true), true, sampledIds);
}

if (typeof module !== 'undefined') module.exports = { p99, sampleSlowRequests, simulate, mount };
if (typeof document !== 'undefined') mount(document);
