import { performance } from "node:perf_hooks";

const main = process.argv.includes("--main");
const concurrency = main ? 1 : 4;
const product = main ? "http://127.0.0.1:8002" : "http://127.0.0.1:18202";
const endpoints = [
  `${product}/products`,
  `${product}/categories`,
];
if (main) endpoints.push("https://localhost:3443/", "https://localhost:3443/products");

for (const url of endpoints) {
  const durations = [];
  const statuses = {};
  let bytes = 0;
  const request = async (record) => {
    const start = performance.now();
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(5000) });
      const length = (await response.arrayBuffer()).byteLength;
      if (!record) return;
      statuses[response.status] = (statuses[response.status] ?? 0) + 1;
      if (response.ok) {
        bytes = length;
        durations.push(performance.now() - start);
      }
    } catch {
      if (record) statuses.network_error = (statuses.network_error ?? 0) + 1;
    }
  };
  for (let warmup = 0; warmup < 5; warmup++) await request(false);
  await Promise.all(Array.from({ length: concurrency }, async () => {
    for (let index = 0; index < 60 / concurrency; index++) await request(true);
  }));
  durations.sort((a, b) => a - b);
  const percentile = (p) => durations[Math.ceil(p * durations.length) - 1]?.toFixed(1);
  console.log(JSON.stringify({
    url, concurrency, samples: durations.length, statuses, bytes,
    p50: percentile(0.50), p95: percentile(0.95), p99: percentile(0.99),
  }));
}
