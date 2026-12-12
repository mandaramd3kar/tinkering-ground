# p99 latency playground

A standalone, dependency-free browser simulation. Open `index.html` from a local checkout and select 2–5 services. No packages, server, or network access are needed to run it.

Each service takes **50 ms on 99 calls and 1,000 ms on one**. The two scenarios differ only in which request receives each slow call. Calls in a request are sequential, so the path latency is their sum.

| Services | Same request: path p99 | Different requests: path p99 | Requests over 500 ms |
| --- | ---: | ---: | ---: |
| 2 | 100 ms | 1,050 ms | 1 vs. 2 |
| 3 | 150 ms | 1,100 ms | 1 vs. 3 |
| 4 | 200 ms | 1,150 ms | 1 vs. 4 |
| 5 | 250 ms | 1,200 ms | 1 vs. 5 |

The five-step path illustrates a fictional checkout: cart, pricing, inventory, fraud screening, and payment authorization. The numbers are synthetic. Nearest-rank p99 is the 99th sorted observation out of 100. With five services, the aligned case has a worse maximum (5,000 ms), despite its lower p99.

Run regression tests with Node.js 18 or later: `node --test p99-latency-playground/app.test.js` from the repository root.

Further reading: Dean and Barroso, [The Tail at Scale](https://research.google/pubs/the-tail-at-scale/).
