import { NextRequest } from "next/server";

import { authorizeAdmin, getAccessToken } from "@/lib/server/auth";
import {
  fetchBackend,
  productServiceUrl,
  relayBackendResponse,
} from "@/lib/server/backend";
import { productCreateSchema } from "@/lib/schemas";

export async function GET(request: NextRequest): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const query = request.nextUrl.searchParams.toString();
  const token = await getAccessToken();
  const response = await fetchBackend(
    `${productServiceUrl}/admin/products${query ? `?${query}` : ""}`,
    { headers: token ? { Authorization: `Bearer ${token}` } : {} },
  );
  return relayBackendResponse(response);
}

export async function POST(request: Request): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const payload = await request.json().catch(() => null);
  const parsed = productCreateSchema.safeParse(payload);
  if (!parsed.success) {
    return Response.json(
      { detail: "Please check the product details." },
      { status: 422 },
    );
  }

  const token = await getAccessToken();
  const response = await fetchBackend(`${productServiceUrl}/products`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(parsed.data),
  });
  return relayBackendResponse(response);
}
