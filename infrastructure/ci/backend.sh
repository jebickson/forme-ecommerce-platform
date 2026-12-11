#!/usr/bin/env bash
set -euo pipefail
service=${SERVICE:?Set SERVICE to a service name}
case " user product cart order payment delivery notification support " in
  *" $service "*) ;;
  *) exit 2 ;;
esac

cd "services/$service-service"
export PYTHONPATH="$(pwd)/../../infrastructure/resilience:$(pwd)/../../infrastructure/api-docs${PYTHONPATH:+:$PYTHONPATH}"
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export ALGORITHM=HS256
export DATABASE_URL='postgresql+asyncpg://ci:fixture-only@127.0.0.1:55432/shop_ci'
export REDIS_URL='redis://127.0.0.1:56379/6'
export TEST_REDIS_URL='redis://127.0.0.1:56379/15'
export RAZORPAY_KEY_ID=rzp_test_ci_fixture
export RAZORPAY_KEY_SECRET=fixture-only
export BREVO_ENABLED=false RESEND_ENABLED=false EMAIL_PROVIDER=smtp SMTP_HOST=
report_args=()
if [[ -n "${SHOP_TEST_XML:-}" ]]; then
  report_args+=(--junitxml="$SHOP_TEST_XML")
fi
pg="shop-ci-pg-$$"
redis="shop-ci-redis-$$"
broker="shop-ci-rabbit-$$"
cleanup() {
  for container in "$pg" "$redis" "$broker"; do
    docker stop "$container" >/dev/null 2>&1 || true
  done
}
trap cleanup EXIT

case "$service" in
  product|order|support|notification)
    docker run -d --rm --name "$pg" -p 127.0.0.1:55432:5432 \
      --health-cmd 'pg_isready -U ci -d shop_ci' --health-interval 2s \
      -e POSTGRES_USER=ci -e POSTGRES_DB=shop_ci -e POSTGRES_PASSWORD=fixture-only postgres:16-alpine >/dev/null
    ;;
esac
case "$service" in
  cart|support)
    docker run -d --rm --name "$redis" -p 127.0.0.1:56379:6379 \
      --health-cmd 'redis-cli ping' --health-interval 2s redis:7-alpine >/dev/null
    ;;
esac
if [[ "$service" == notification ]]; then
  docker run -d --rm --name "$broker" -p 127.0.0.1:55672:5672 \
    -e RABBITMQ_DEFAULT_USER=ci -e RABBITMQ_DEFAULT_PASS=fixture-only \
    --health-cmd 'rabbitmq-diagnostics -q check_running' --health-start-period 20s --health-interval 3s \
    rabbitmq:3.13-management-alpine >/dev/null
  export RABBITMQ_HOST=127.0.0.1 RABBITMQ_PORT=55672 RABBITMQ_USER=ci RABBITMQ_PASSWORD=fixture-only
  export SUPPORT_NOTIFICATION_BROKER_TEST=1 SUPPORT_NOTIFICATION_POSTGRES_TEST=1
fi
if [[ "$service" == user ]]; then
  python -m pip install 'poetry==2.2.1'
  poetry install --only main,dev --no-interaction
  poetry run python -m pytest -q -p no:cacheprovider "${report_args[@]}"
  exit
fi

requirements=(-r requirements.txt -r requirements-dev.txt)
if [[ -f requirements-observability.txt ]]; then requirements+=(-r requirements-observability.txt); fi
python -m pip install "${requirements[@]}"
for container in "$pg" "$redis" "$broker"; do
  if ! docker inspect "$container" >/dev/null 2>&1; then continue; fi
  for ((attempt=0; attempt<60; attempt++)); do
    if [[ "$(docker inspect -f '{{.State.Health.Status}}' "$container")" == healthy ]]; then break; fi
    sleep 2
  done
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$container")" == healthy ]]
done
case "$service" in
  product) export INVENTORY_TEST_DATABASE_URL="$DATABASE_URL" ;;
  order) export COUPON_TEST_POSTGRES_URL="$DATABASE_URL" ;;
  support)
    alembic upgrade head
    alembic current --check-heads
    export SUPPORT_POSTGRES_REGRESSION=1
    ;;
esac
python -m pytest -q --asyncio-mode=auto -p no:cacheprovider "${report_args[@]}"
if [[ "$service" == product ]]; then
  PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s ../../infrastructure/observability/runtime -p test_observability.py
  PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s ../../infrastructure/api-docs -p test_docs.py
fi
