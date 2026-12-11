const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const { test } = require("node:test");

const frontend = path.resolve(__dirname, "../../frontend");
const localRequire = createRequire(path.join(frontend, "package.json"));
const ts = localRequire("typescript");
const { NextRequest } = localRequire("next/server");
const origin = "https://shop.example.test";
process.env.APP_ORIGIN = origin;
process.env.NODE_ENV = "production";
process.env.STRICT_CSP = "1";

function load(file, mocks = {}) {
  const code = ts.transpileModule(fs.readFileSync(path.join(frontend, file), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const module = { exports: {} };
  new Function("exports", "require", "module", code)(module.exports, (name) => mocks[name] ?? localRequire(name), module);
  return module.exports;
}

const { proxy } = load("src/proxy.ts");

test("same-origin credentialed write is accepted and cross-origin write is rejected", () => {
  function write(source, site) {
    return proxy(new NextRequest(`${origin}/api/cart/items`, { method: "POST", headers: {
      origin: source, "sec-fetch-site": site, cookie: "store_access=fixture", "content-length": "64",
    } }));
  }
  assert.equal(write(origin, "same-origin").headers.get("x-middleware-next"), "1");
  assert.equal(write("https://attacker.example.test", "cross-site").status, 403);
});

test("strict HTTPS document policy allows the same-origin WebSocket and uses a nonce", () => {
  const response = proxy(new NextRequest(`${origin}/support`));
  const csp = response.headers.get("content-security-policy");
  assert.match(csp, /script-src 'nonce-[a-f0-9]+' 'strict-dynamic'/);
  assert.match(csp, /connect-src 'self' wss:\/\/shop\.example\.test/);
  assert.equal(response.headers.get("cache-control"), "private, no-store");
});

test("production session cookies have host-only Secure, HttpOnly and SameSite attributes", async () => {
  const calls = [];
  const { setSessionCookies } = load("src/lib/server/session-cookies.ts", {
    "server-only": {}, "next/headers": { cookies: async () => ({ set: (...args) => calls.push(args) }) },
  });
  await setSessionCookies({ access_token: "fixture-access", refresh_token: "fixture-refresh", token_type: "bearer" });
  assert.deepEqual(calls.map(([key]) => key), ["store_access", "store_refresh"]);
  for (const [, , options] of calls) {
    assert.equal(options.secure, true);
    assert.equal(options.httpOnly, true);
    assert.equal(options.sameSite, "lax");
    assert.equal(options.domain, undefined);
  }
});
