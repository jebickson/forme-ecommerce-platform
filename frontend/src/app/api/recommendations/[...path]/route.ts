import { NextRequest } from "next/server";

import { authenticatedBackendRequest } from "@/lib/server/auth";
import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

type Context = { params: Promise<{ path: string[] }> };

async function relay(request: NextRequest, context: Context): Promise<Response> {
  const { path } = await context.params;
  const suffix = path.map(encodeURIComponent).join("/");
  const query = request.nextUrl.searchParams.toString();
  const url = `${productServiceUrl}/recommendations/${suffix}${query ? `?${query}` : ""}`;
  const publicRead = request.method === "GET" && (
    suffix === "trending" ||
    /^products\/[0-9a-f-]+\/(similar|frequently-bought-together)$/i.test(suffix)
  );
  const init: RequestInit = { method: request.method };
  if (request.method !== "GET" && request.method !== "HEAD") {
    const body = await request.text();
    if (body.length > 16_384) return Response.json({ detail: "Request body is too large." }, { status: 413 });
    init.headers = { "Content-Type": "application/json" };
    init.body = body;
  }
  const response = publicRead ? await fetchBackend(url, init) : await authenticatedBackendRequest(url, init);
  return relayBackendResponse(response);
}

export const GET = relay;
export const POST = relay;
export const PUT = relay;
export const DELETE = relay;
