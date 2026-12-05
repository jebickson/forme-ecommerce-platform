import { NextRequest } from "next/server";

import { authorizeAdmin, getAccessToken } from "@/lib/server/auth";
import {
  fetchBackend,
  productServiceUrl,
  relayBackendResponse,
} from "@/lib/server/backend";
import { productUpdateSchema } from "@/lib/schemas";

type RouteParams = { params: Promise<{ id: string }> };

export async function PATCH(
  request: Request,
  context: RouteParams,
): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const payload = await request.json().catch(() => null);
  const parsed = productUpdateSchema.strict().safeParse(payload);
  if (!parsed.success || Object.keys(parsed.data ?? {}).length === 0) {
    return Response.json(
      { detail: "Provide valid product fields to update." },
      { status: 422 },
    );
  }

  const { id } = await context.params;
  const token = await getAccessToken();
  const response = await fetchBackend(
    `${productServiceUrl}/products/${encodeURIComponent(id)}`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(parsed.data),
    },
  );
  return relayBackendResponse(response);
}

export async function DELETE(
  _request: NextRequest,
  context: RouteParams,
): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const { id } = await context.params;
  const token = await getAccessToken();
  const response = await fetchBackend(
    `${productServiceUrl}/products/${encodeURIComponent(id)}`,
    {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    },
  );
  return relayBackendResponse(response);
}
