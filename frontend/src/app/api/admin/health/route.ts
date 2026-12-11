import { authorizeAdmin } from "@/lib/server/auth";
import {
  cartServiceUrl,
  deliveryServiceUrl,
  notificationServiceUrl,
  orderServiceUrl,
  paymentServiceUrl,
  productServiceUrl,
  supportServiceUrl,
  userServiceUrl,
} from "@/lib/server/backend";

const services = [
  ["user-service", "User Service", userServiceUrl],
  ["product-service", "Product Service", productServiceUrl],
  ["cart-service", "Cart Service", cartServiceUrl],
  ["order-service", "Order Service", orderServiceUrl],
  ["payment-service", "Payment Service", paymentServiceUrl],
  ["delivery-service", "Delivery Service", deliveryServiceUrl],
  ["notification-service", "Notification Service", notificationServiceUrl],
  ["support-service", "Support Service", supportServiceUrl],
] as const;

const prometheus = process.env.OBSERVABILITY_PROMETHEUS_URL ?? "http://127.0.0.1:9090";
const incidents = process.env.OBSERVABILITY_INCIDENT_URL ?? "http://127.0.0.1:9190";

async function samples(expression: string) {
  try {
    const response = await fetch(`${prometheus}/api/v1/query?${new URLSearchParams({ query: expression })}`, {
      cache: "no-store", signal: AbortSignal.timeout(1800),
    });
    if (!response.ok) return null;
    const document = await response.json() as {
      status: string;
      data?: { result?: { metric: Record<string, string>; value: [number, string] }[] };
    };
    if (document.status !== "success" || !Array.isArray(document.data?.result)) return null;
    return document.data.result.flatMap(({ metric, value }) => {
      const amount = Number(value[1]);
      return Number.isFinite(amount) ? [{ metric, amount }] : [];
    });
  } catch {
    return null;
  }
}

async function query(expression: string, label: "service" | "job" | "dependency" | "queue") {
  const rows = await samples(expression);
  return rows === null ? null : new Map(rows.flatMap(({ metric, amount }) =>
    metric[label] ? [[metric[label], amount] as const] : []));
}

async function probe(id: string, name: string, baseUrl: string) {
  try {
    const response = await fetch(`${baseUrl}/health`, { cache: "no-store", signal: AbortSignal.timeout(2400), redirect: "error" });
    return { id, name, status: response.ok ? "healthy" : "unavailable", http_status: response.status,
      checked_at: response.ok ? Date.now() / 1000 : null };
  } catch {
    return { id, name, status: "unavailable", http_status: null, checked_at: null };
  }
}

async function recentIncidents() {
  try {
    const response = await fetch(`${incidents}/incidents`, {
      cache: "no-store", signal: AbortSignal.timeout(1800),
    });
    if (!response.ok) return null;
    const { incidents: history } = await response.json() as {
      incidents?: { name: string; status: string; service?: string; job?: string; started_at: string; ended_at?: string }[];
    };
    if (!Array.isArray(history)) return null;
    return history.slice(0, 8).filter((item) => typeof item.name === "string"
      && ["firing", "resolved"].includes(item.status)).map((item) => ({
      name: item.name, status: item.status, target: item.service ?? item.job ?? null,
      started_at: item.started_at, ended_at: item.ended_at ?? null,
    }));
  } catch {
    return null;
  }
}

export async function GET(): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const [results, uptime, latency, infra, dependencies, history, healthHistory, restarts, failures, retries, circuits, deadLetters] = await Promise.all([
    Promise.all(services.map(([id, name, baseUrl]) => probe(id, name, baseUrl))),
    query('time() - shop_process_start_time_seconds{job="application"}', "service"),
    query("histogram_quantile(.95, sum by(service,le)(rate(shop_http_request_duration_seconds_bucket[5m])))", "service"),
    query('up{job=~"rabbitmq|caddy"} or (shop_docker_collect_success and up{job="docker"} == 1) or up{job="docker"} == 0', "job"),
    query("min by(dependency)(shop_dependency_up)", "dependency"),
    recentIncidents(),
    query("max by(service)(max_over_time(shop_service_last_ready_timestamp_seconds[12h]))", "service"),
    query('sum by(service)(shop_docker_restarts_total) and on() (shop_docker_collect_success == 1 and up{job="docker"} == 1)', "service"),
    query('sum by(service)(increase(shop_http_request_duration_seconds_count{status=~"5.."}[15m]))', "service"),
    query('sum by(service)(increase(shop_downstream_resilience_events_total{event="retry"}[15m]))', "service"),
    samples('max by(service, dependency, state)(shop_circuit_state) == 1'),
    query('sum by(queue)(rabbitmq_detailed_queue_messages_ready{queue=~".*dead-letter.*"})', "queue"),
  ]);

  return Response.json({
    services: results.map((service) => ({
      ...service,
      uptime_seconds: service.status === "healthy" ? uptime?.get(service.id) ?? null : null,
      p95_ms: service.status === "healthy" && latency?.has(service.id) ? latency.get(service.id)! * 1000 : null,
      last_success_seconds: service.checked_at ?? healthHistory?.get(service.id) ?? null,
      restarts: restarts?.get(service.id) ?? null,
      failures_15m: failures?.get(service.id) ?? null,
      retries_15m: retries?.get(service.id) ?? null,
    })),
    infrastructure: [
      ["PostgreSQL", dependencies?.get("postgres")],
      ["Redis", dependencies?.get("redis")],
      ["RabbitMQ", infra?.get("rabbitmq")],
      ["Caddy ingress", infra?.get("caddy")],
      ["Docker collector", infra?.get("docker")],
    ].map(([name, value]) => ({ name, status: value === 1 ? "healthy" : value === 0 ? "unavailable" : "unknown" })),
    incidents: history,
    circuits: circuits?.flatMap(({ metric }) => {
      const { service, dependency, state } = metric;
      return services.some(([id]) => id === service) && services.some(([id]) => id === dependency)
        && ["closed", "open", "half_open"].includes(state) ? [{ service, dependency, state }] : [];
    }) ?? null,
    dead_letters: deadLetters && Array.from(deadLetters, ([queue, count]) => ({ queue, count })),
  }, { headers: { "Cache-Control": "private, no-store" } });
}
