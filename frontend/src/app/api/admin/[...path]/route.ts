import { NextRequest } from "next/server";

import { authorizeAdmin, authorizeSupportAgent, getAccessToken } from "@/lib/server/auth";
import {
  deliveryServiceUrl,
  fetchBackend,
  notificationServiceUrl,
  orderServiceUrl,
  paymentServiceUrl,
  productServiceUrl,
  supportServiceUrl,
  relayBackendResponse,
  userServiceUrl,
} from "@/lib/server/backend";

const adminEndpoints: Record<string, string> = {
  "after-sales": `${orderServiceUrl}/admin/after-sales`,
  orders: `${orderServiceUrl}/admin/orders`,
  "order-metrics": `${orderServiceUrl}/admin/orders/metrics`,
  analytics: `${orderServiceUrl}/admin/orders/analytics`,
  payments: `${paymentServiceUrl}/admin/payments`,
  invoices: `${orderServiceUrl}/admin/invoices`,
  "credit-notes": `${orderServiceUrl}/admin/invoices/credit-notes`,
  "payment-metrics": `${paymentServiceUrl}/admin/payments/metrics`,
  "payment-analytics": `${paymentServiceUrl}/admin/payments/analytics`,
  customers: `${userServiceUrl}/admin/users`,
  "customer-metrics": `${userServiceUrl}/admin/users/metrics`,
  "customer-analytics": `${userServiceUrl}/admin/users/analytics`,
  "product-metrics": `${productServiceUrl}/admin/products/metrics`,
  search: `${productServiceUrl}/admin/search`,
  inventory: `${productServiceUrl}/admin/inventory`,
  categories: `${productServiceUrl}/categories`,
  shipments: `${deliveryServiceUrl}/admin/shipments`,
  "email-deliveries": `${notificationServiceUrl}/admin/email-deliveries`,
  support: `${supportServiceUrl}/admin/support`,
};

type AdminRouteContext = {
  params: Promise<{ path: string[] }>;
};

async function relayAdminRequest(
  request: NextRequest,
  context: AdminRouteContext,
): Promise<Response> {
  const { path } = await context.params;
  const authorization = path[0] === "support" ? await authorizeSupportAgent() : await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const [resource, ...segments] = path;
  const baseUrl = resource ? adminEndpoints[resource] : undefined;
  const [id, action] = segments;
  const validId = id && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id);
  const validPromotionId = segments.length === 2 && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(segments[1]);
  const allowed = segments.length === 0
    ? request.method === "GET" || (resource === "categories" && request.method === "POST")
    : (validId && (
        (resource === "customers" && segments.length === 1 && request.method === "GET") ||
        (resource === "categories" && segments.length === 1 &&
          ["PATCH", "DELETE"].includes(request.method)) ||
        (resource === "after-sales" && segments.length === 2 && action === "actions" &&
          request.method === "POST") ||
        (resource === "invoices" && segments.length === 2 && action === "download" && request.method === "GET") ||
        (resource === "invoices" && segments.length === 2 && action === "retry" && request.method === "POST") ||
        (resource === "credit-notes" && segments.length === 2 && action === "download" && request.method === "GET") ||
        (resource === "shipments" && segments.length === 2 && action === "status" &&
          request.method === "PATCH")
      )) ||
      (resource === "search" && segments.length === 1 && segments[0] === "analytics" && request.method === "GET") ||
      (resource === "search" && segments.length === 1 && segments[0] === "synonyms" && ["GET", "PUT"].includes(request.method)) ||
      (resource === "search" && segments.length === 1 && segments[0] === "promotions" && request.method === "GET") ||
      (resource === "search" && segments.length === 2 && segments[0] === "synonyms" && request.method === "DELETE") ||
      (resource === "search" && segments.length === 2 && segments[0] === "promotions" && validPromotionId && ["PUT", "DELETE"].includes(request.method));
  const supportAllowed = resource === "support" && (
    (segments.length === 0 && request.method === "GET") ||
    (segments.length === 1 && segments[0] === "tickets" && request.method === "GET") ||
    (segments.length === 1 && segments[0] === "metrics" && request.method === "GET") ||
    (segments.length === 1 && segments[0] === "agents" && request.method === "GET") ||
    (segments.length === 2 && segments[0] === "tickets" && ["GET", "PATCH"].includes(request.method) && /^[0-9a-f-]{36}$/i.test(segments[1])) ||
    (segments.length === 3 && segments[0] === "tickets" && segments[2] === "attachments" && request.method === "GET" && /^[0-9a-f-]{36}$/i.test(segments[1])) ||
    (segments.length === 3 && segments[0] === "tickets" && segments[2] === "audit" && request.method === "GET" && /^[0-9a-f-]{36}$/i.test(segments[1])) ||
    (segments.length === 3 && segments[0] === "tickets" && segments[2] === "messages" && ["GET", "POST"].includes(request.method) && /^[0-9a-f-]{36}$/i.test(segments[1]))
  );
  const inventoryAllowed = resource === "inventory" && (
    (segments.length === 1 && id === "export" && request.method === "GET") ||
    (segments.length === 2 && validId && (
      (action === "movements" && request.method === "GET") ||
      (action === "adjust" && request.method === "POST") ||
      (action === "threshold" && request.method === "PATCH")
    ))
  );
  if (!resource || !Object.hasOwn(adminEndpoints, resource) || !baseUrl || (!allowed && !supportAllowed && !inventoryAllowed)) {
    return Response.json({ detail: "Admin endpoint not found." }, { status: 404 });
  }

  const token = await getAccessToken();
  if (!token) {
    return Response.json({ detail: "Sign in to continue." }, { status: 401 });
  }
  const query = request.nextUrl.searchParams.toString();
  const suffix = segments.map(encodeURIComponent).join("/");
  const url = `${baseUrl}${suffix ? `/${suffix}` : ""}${query ? `?${query}` : ""}`;
  const headers = new Headers({ Authorization: `Bearer ${token}` });
  const init: RequestInit = { method: request.method, headers };

  if (request.method !== "GET" && request.method !== "HEAD") {
    const body = await request.text();
    if (body.length > 128_000) {
      return Response.json({ detail: "Request body is too large." }, { status: 413 });
    }
    headers.set("Content-Type", "application/json");
    init.body = body;
  }

  const response = await fetchBackend(url, init);
  if (resource === "inventory" && id === "export" && response.ok) {
    return new Response(response.body, {
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="inventory.csv"',
        "Cache-Control": "private, no-store",
      },
    });
  }
  if (resource === "support" && request.method === "POST" && segments[2] === "messages" && response.status >= 500) {
    return Response.json(
      { detail: "Support could not confirm the reply. Your text is kept. Retry to check the same message without posting it twice." },
      { status: response.status },
    );
  }
  return relayBackendResponse(response);
}

export async function GET(
  request: NextRequest,
  context: AdminRouteContext,
): Promise<Response> {
  return relayAdminRequest(request, context);
}

export async function POST(
  request: NextRequest,
  context: AdminRouteContext,
): Promise<Response> {
  return relayAdminRequest(request, context);
}

export async function PATCH(
  request: NextRequest,
  context: AdminRouteContext,
): Promise<Response> {
  return relayAdminRequest(request, context);
}

export async function DELETE(
  request: NextRequest,
  context: AdminRouteContext,
): Promise<Response> {
  return relayAdminRequest(request, context);
}
