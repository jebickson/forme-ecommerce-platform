#!/usr/bin/env bash
set -euo pipefail

# The project name and environment file are deliberately independent of local deployment.
[[ ${GITHUB_ACTIONS:-} == true || ${SHOP_ALLOW_ISOLATED_CI:-} == yes ]]
umask 077
state=frontend/playwright/.auth/security-ci/stack.env
if [[ -e "$state" ]]; then
  echo "Run in a clean checkout: the isolated CI fixture directory already exists."
  exit 1
fi
project="shop-ci-${GITHUB_RUN_ID:-$$}-${GITHUB_RUN_ATTEMPT:-1}"
scratch="$(mktemp -d)"
repo="$PWD"
export RAZORPAY_KEY_ID=rzp_test_ci_fixture RAZORPAY_KEY_SECRET=fixture-only
export RAZORPAY_WEBHOOK_SECRET=fixture-only
export SHOP_BROWSER_ORIGIN=https://localhost:13443
export USER_ALLOWED_ORIGINS="$SHOP_BROWSER_ORIGIN"
export SUPPORT_ALLOWED_ORIGINS="$SHOP_BROWSER_ORIGIN"
export NEXT_PUBLIC_SUPPORT_WS_URL=wss://localhost:13443
export APP_ORIGIN="$SHOP_BROWSER_ORIGIN" STRICT_CSP=1
export SECURITY_E2E_ORIGIN="$SHOP_BROWSER_ORIGIN" SECURITY_E2E_ISOLATED=1 SECURITY_E2E_MAILPIT=1
export SHOP_CI_CHECKOUT=1
export CI=true
node frontend/tests/setup-security-auth.mjs --init
compose=(docker compose --env-file "$state" -p "$project" -f docker-compose.yml \
  -f frontend/tests/security-e2e.compose.yml -f infrastructure/ci/compose.yml)
cleanup() {
  cd "$repo"
  if [[ -n "${frontend_pid:-}" ]]; then kill "$frontend_pid" 2>/dev/null || true; fi
  docker stop "$project-caddy" >/dev/null 2>&1 || true
  "${compose[@]}" stop -t 5 >/dev/null 2>&1 || true
}
trap cleanup EXIT

"${compose[@]}" config --quiet
node infrastructure/security/initialize-credentials.mjs "$PWD/.local-backups/ci/$project.env"
"${compose[@]}" --env-file ".local-backups/ci/$project.env" \
  -f docker-compose.secure.yml config --quiet
SHOP_GRAFANA_ADMIN_PASSWORD="$(node -p 'require("crypto").randomBytes(24).toString("hex")')" \
  "${compose[@]}" --env-file ".local-backups/ci/$project.env" \
    -f docker-compose.secure.yml -f docker-compose.monitoring.yml --profile observability config --quiet

"${compose[@]}" up -d --wait --wait-timeout 300 --no-build
node frontend/tests/setup-security-auth.mjs --register
export ADMIN_USER_IDS="$(sed -n 's/^ADMIN_USER_IDS=//p' "$state")"
"${compose[@]}" up -d --wait --wait-timeout 300 --no-build
for service in user product order payment delivery notification support; do
  echo "Validate $service database revision"
  "${compose[@]}" exec -T "$service-service" alembic current --check-heads
done
if [[ ${SHOP_REHEARSE_BACKUP:-} == yes ]]; then
  bash infrastructure/ci/rehearse-backup.sh "$project" "$state" "$scratch"
fi

docker run -d --rm --network host --name "$project-caddy" \
  -e SHOP_TLS_DATA=/data -e SHOP_TLS_PORT=13443 -e SHOP_CADDY_METRICS_PORT=19188 \
  -e SHOP_FRONTEND_PORT=13228 -e SHOP_SUPPORT_PORT=18208 \
  --mount "type=bind,src=$PWD/infrastructure/security/Caddyfile,dst=/etc/caddy/Caddyfile,readonly" \
  caddy:2-alpine >/dev/null

for mapping in USER:18201 PRODUCT:18202 CART:18203 ORDER:18204 PAYMENT:18205 DELIVERY:18206 NOTIFICATION:18207 SUPPORT:18208; do
  export "${mapping%:*}_SERVICE_URL=http://127.0.0.1:${mapping#*:}"
done
cd frontend
npm run build
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 13228 >"$scratch/frontend.log" 2>&1 &
frontend_pid=$!
for ((attempt=0; attempt<45; attempt++)); do
  if curl --silent --fail --insecure --noproxy '*' https://localhost:13443/login >/dev/null; then break; fi
  sleep 2
done
curl --silent --fail --insecure --noproxy '*' https://localhost:13443/login >/dev/null
node tests/setup-security-auth.mjs

# Save only aggregate reporter counts. Browser traces, credentials and raw failures stay on the runner.
report="${RUNNER_TEMP:-$scratch}/shop-browser-summary.txt"
status=0
PLAYWRIGHT_JSON_OUTPUT_FILE="$scratch/storefront.json" npx --no-install playwright test \
  --reporter=json --workers=2 \
  cart-add.spec.ts checkout-addresses.spec.ts order-after-sales.spec.ts \
  password-recovery.spec.ts reviews.spec.ts wishlist.spec.ts || status=1
PLAYWRIGHT_JSON_OUTPUT_FILE="$scratch/authenticated.json" npx --no-install playwright test \
  --config playwright.security.config.ts --reporter=json --workers=1 || status=1
node ../infrastructure/ci/browser-summary.mjs "$scratch" | tee "$report"
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then cat "$report" >>"$GITHUB_STEP_SUMMARY"; fi
exit "$status"
