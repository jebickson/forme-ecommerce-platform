import { readFileSync } from "node:fs";
import { join } from "node:path";

for (const suite of ["storefront", "authenticated", ...process.argv.slice(3)]) {
  try {
    const { stats } = JSON.parse(readFileSync(join(process.argv[2], suite + ".json"), "utf8"));
    const fields = ["expected", "unexpected", "flaky", "skipped"];
    if (!fields.every((field) => Number.isSafeInteger(stats?.[field]))) throw new Error("Invalid totals");
    console.log([suite, ...fields.map((field) => field + "=" + stats[field])].join(" "));
  } catch {
    console.log(suite + ": no complete Playwright report");
    process.exitCode = 1;
  }
}
