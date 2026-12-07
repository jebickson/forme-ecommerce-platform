import { NextRequest } from "next/server";

import { authorizeAdmin, getAccessToken } from "@/lib/server/auth";
import {
  fetchBackend,
  orderServiceUrl,
  paymentServiceUrl,
  productServiceUrl,
  relayBackendResponse,
  userServiceUrl,
} from "@/lib/server/backend";

export async function POST(request: NextRequest): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const token = await getAccessToken();
  if (!token) return Response.json({ detail: "Sign in to continue." }, { status: 401 });
  const format = request.nextUrl.searchParams.get("format");
  if (format !== "csv" && format !== "xlsx" && format !== "pdf") {
    return Response.json({ detail: "Choose CSV, Excel, or PDF format." }, { status: 422 });
  }
  const raw = await request.text();
  if (raw.length > 1024) return Response.json({ detail: "Request is too large." }, { status: 413 });
  let body: { start_date?: unknown; end_date?: unknown } | null;
  try {
    body = JSON.parse(raw) as { start_date?: unknown; end_date?: unknown } | null;
  } catch {
    return Response.json({ detail: "Request body must be valid JSON." }, { status: 400 });
  }
  const validDate = (value: unknown): value is string => {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const date = new Date(`${value}T00:00:00Z`);
    return !Number.isNaN(date.valueOf()) && date.toISOString().slice(0, 10) === value;
  };
  if (!body || !validDate(body.start_date) || !validDate(body.end_date)) {
    return Response.json({ detail: "Use valid YYYY-MM-DD dates." }, { status: 422 });
  }
  const start = Date.parse(`${body.start_date}T00:00:00Z`);
  const end = Date.parse(`${body.end_date}T00:00:00Z`);
  if (end < start || (end - start) / 86_400_000 > 365) {
    return Response.json({ detail: "Date range must be valid and no longer than 366 days." }, { status: 422 });
  }

  const query = new URLSearchParams({ start_date: body.start_date, end_date: body.end_date });
  const headers = { Authorization: `Bearer ${token}` };
  const endpoints = [
    `${orderServiceUrl}/admin/orders/analytics?${query}`,
    `${paymentServiceUrl}/admin/payments/analytics?${query}`,
    `${userServiceUrl}/admin/users/analytics?${query}`,
    `${productServiceUrl}/admin/products/metrics`,
  ];
  const responses = await Promise.all(endpoints.map((url) => fetchBackend(url, { headers })));
  const failed = responses.find((response) => !response.ok);
  if (failed) return relayBackendResponse(failed);

  const [orders, payments, customers, products] = await Promise.all(responses.map((response) => response.json()));
  const reportResponse = await fetchBackend(`${orderServiceUrl}/admin/analytics/export?format=${format}`, {
    method: "POST",
    headers: { ...headers, "Content-Type": "application/json" },
    body: JSON.stringify({ orders, payments, customers, products }),
  });
  if (!reportResponse.ok) return relayBackendResponse(reportResponse);
  return new Response(await reportResponse.arrayBuffer(), {
    status: reportResponse.status,
    headers: {
      "Content-Type": reportResponse.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": reportResponse.headers.get("content-disposition") ?? "attachment",
      "Cache-Control": "private, no-store",
    },
  });
}
