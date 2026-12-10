import { authorizeAdmin } from "@/lib/server/auth";
import {
  cartServiceUrl,
  deliveryServiceUrl,
  fetchBackend,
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

async function query(expression: string, label: "service" | "job" | "dependency") {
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
    return new Map(document.data.result.flatMap(({ metric, value }) => {
      const key = metric[label];
      const amount = Number(value[1]);
      return key && Number.isFinite(amount) ? [[key, amount] as const] : [];
    }));
  } catch {
    return null;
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

  const [results, uptime, latency, infra, dependencies, history] = await Promise.all([
    Promise.all(services.map(async ([id, name, baseUrl]) => {
      const response = await fetchBackend(`${baseUrl}/health`, { signal: AbortSignal.timeout(1800) });
      return {
        id, name,
        status: response.ok ? "healthy" : "unavailable",
        http_status: response.status,
      };
    })),
    query('time() - shop_process_start_time_seconds{job="application"}', "service"),
    query("histogram_quantile(.95, sum by(service,le)(rate(shop_http_request_duration_seconds_bucket[5m])))", "service"),
    query('up{job=~"rabbitmq|caddy"} or (shop_docker_collect_success and up{job="docker"} == 1) or up{job="docker"} == 0', "job"),
    query("min by(dependency)(shop_dependency_up)", "dependency"),
    recentIncidents(),
  ]);

  return Response.json({
    services: results.map((service) => ({
      ...service,
      uptime_seconds: service.status === "healthy" ? uptime?.get(service.id) ?? null : null,
      p95_ms: service.status === "healthy" && latency?.has(service.id) ? latency.get(service.id)! * 1000 : null,
    })),
    infrastructure: [
      ["PostgreSQL", dependencies?.get("postgres")],
      ["Redis", dependencies?.get("redis")],
      ["RabbitMQ", infra?.get("rabbitmq")],
      ["Caddy ingress", infra?.get("caddy")],
      ["Docker collector", infra?.get("docker")],
    ].map(([name, value]) => ({ name, status: value === 1 ? "healthy" : value === 0 ? "unavailable" : "unknown" })),
    incidents: history,
  }, { headers: { "Cache-Control": "private, no-store" } });
}
