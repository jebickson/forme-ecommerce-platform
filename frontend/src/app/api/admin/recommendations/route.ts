import { authorizeAdmin, getAccessToken } from "@/lib/server/auth";
import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function GET(): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;
  const token = await getAccessToken();
  if (!token) return Response.json({ detail: "Sign in to continue." }, { status: 401 });
  return relayBackendResponse(await fetchBackend(`${productServiceUrl}/admin/recommendations`, { headers: { Authorization: `Bearer ${token}` } }));
}
