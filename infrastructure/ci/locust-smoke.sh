#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true ]]
project="shop-load-ci-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:-1}"
runner=infrastructure/load-testing/runner.py
cleanup() {
  python3 "$runner" "$project" stop >/dev/null 2>&1 || true
}
trap cleanup EXIT
python3 "$runner" "$project" start
python3 "$runner" "$project" run --profile baseline --users 10 --seconds 30 --label smoke
python3 infrastructure/ci/report.py locust \
  ".local-backups/load-testing/$project/reports/smoke-1-10-result.json" \
  "$RUNNER_TEMP/shop-locust-smoke.json"
