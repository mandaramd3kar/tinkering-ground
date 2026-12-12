# p99 latency playground

Open `index.html` from a local checkout. No packages, server, or network are needed. Each page load samples two distinct request IDs from a run of 100; reload to draw a new pair.

Each request goes through exactly two sequential services. Each service takes **50 ms on 99 calls and 1,000 ms on one**. The first scenario puts both slow calls on the same sampled request. The second moves Service B's slow call to the other sampled request. The table shows those two request IDs and the durations in execution order.

| Slow-call placement | Path p99 | Worst request | Requests over 500 ms |
| --- | ---: | ---: | ---: |
| Same request | 100 ms | 2,000 ms | 1 of 100 |
| Different requests | 1,050 ms | 1,050 ms | 2 of 100 |

Both service dashboards still show **50 ms p99**. Nearest-rank p99 is the 99th observation **after sorting by duration**, regardless of execution order.

Run regression tests with Node.js 18 or later: `node --test p99-latency-playground/app.test.js` from the repository root.

Further reading: Dean and Barroso, [The Tail at Scale](https://research.google/pubs/the-tail-at-scale/).
