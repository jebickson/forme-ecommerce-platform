import { authorizeAdmin, getAccessToken } from "@/lib/server/auth";
import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function PATCH(request: Request): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;
  const token = await getAccessToken();
  if (!token) return Response.json({ detail: "Sign in to continue." }, { status: 401 });
  const body = await request.text();
  if (body.length > 16_384) return Response.json({ detail: "Request body is too large." }, { status: 413 });
  return relayBackendResponse(await fetchBackend(`${productServiceUrl}/admin/recommendations/config`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body,
  }));
}
