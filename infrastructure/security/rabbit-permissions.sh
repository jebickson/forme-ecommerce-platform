#!/bin/sh
set -eu
rm -f /tmp/rabbitmq-app-configured

rabbitmq-server &
broker_pid=$!
trap 'kill -TERM "$broker_pid" 2>/dev/null || true; wait "$broker_pid" || true' EXIT
trap 'exit 0' TERM INT
until rabbitmq-diagnostics -q ping >/dev/null 2>&1; do
    kill -0 "$broker_pid"
    sleep 2
done
rabbitmqctl await_startup >/dev/null

account() {
    if rabbitmqctl -q list_users | cut -f1 | grep -Fxq "$1"; then
        rabbitmqctl -q change_password "$1" "$2" >/dev/null
    else
        rabbitmqctl -q add_user "$1" "$2" >/dev/null
    fi
    rabbitmqctl -q set_user_tags "$1" >/dev/null
}

domain='^forme\.events$'
deny='^$'
publisher() {
    account "$1" "$2"
    rabbitmqctl -q set_permissions -p / "$1" "$domain" "$domain" "$deny" >/dev/null
    rabbitmqctl -q set_topic_permissions -p / "$1" forme.events "$3" "$deny" >/dev/null
}

account shop_broker_operator "$BROKER_OPERATOR_PASSWORD"
rabbitmqctl -q set_user_tags shop_broker_operator administrator >/dev/null
rabbitmqctl -q set_permissions -p / shop_broker_operator '.*' '.*' '.*' >/dev/null

publisher shop_user "$BROKER_USER_PASSWORD" '^account\.'
publisher shop_product "$BROKER_PRODUCT_PASSWORD" '^(review|inventory)\.'
publisher shop_support "$BROKER_SUPPORT_PASSWORD" '^support\.'

account shop_order "$BROKER_ORDER_PASSWORD"
rabbitmqctl -q set_permissions -p / shop_order '^forme\.(events|order\.invoices\.v1)$' '^forme\.(events|order\.invoices\.v1)$' '^forme\.(events|order\.invoices\.v1)$' >/dev/null
rabbitmqctl -q set_topic_permissions -p / shop_order forme.events '^(order|return|invoice|credit[_-]note)\.' '^(payment|refund)\.completed\.v1$' >/dev/null

account shop_payment "$BROKER_PAYMENT_PASSWORD"
rabbitmqctl -q set_permissions -p / shop_payment '^forme\.(events|payment\.events)$' '^forme\.(events|payment\.events)$' "$deny" >/dev/null
rabbitmqctl -q set_topic_permissions -p / shop_payment forme.events '^(payment|refund)\.' "$deny" >/dev/null

account shop_delivery "$BROKER_DELIVERY_PASSWORD"
delivery_recovery='delivery\.payment\.(recovery|retry|dead-letter)\.v1'
rabbitmqctl -q set_permissions -p / shop_delivery "^forme\.(events|payment\.events|payment\.completed\.v1|$delivery_recovery)$" "^forme\.(events|payment\.completed\.v1|$delivery_recovery)$" "^forme\.(payment\.(events|completed\.v1)|$delivery_recovery)$" >/dev/null
rabbitmqctl -q set_topic_permissions -p / shop_delivery forme.events '^shipment\.' "$deny" >/dev/null

account shop_notification "$BROKER_NOTIFICATION_PASSWORD"
notification='^forme\.(events|notification\.(events\.v1|retry\.10s(\.exchange)?|dead-letter\.v1(\.exchange)?))$'
rabbitmqctl -q set_permissions -p / shop_notification "$notification" "$notification" "$notification" >/dev/null
rabbitmqctl -q set_topic_permissions -p / shop_notification forme.events '^notification\.retry$' '.*' >/dev/null

# Leave old broker records and topology intact for rollback. Disable the old
# shared user's access during this profile so it cannot publish or consume.
for legacy in "$RABBITMQ_APP_USER" guest; do
    case "$legacy" in shop_*) continue ;; esac
    if rabbitmqctl -q list_users | cut -f1 | grep -Fxq "$legacy"; then
        rabbitmqctl -q clear_permissions -p / "$legacy" >/dev/null
        rabbitmqctl -q set_user_tags "$legacy" >/dev/null
    fi
done
touch /tmp/rabbitmq-app-configured
wait "$broker_pid"
