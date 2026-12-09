import { cookies } from "next/headers";
import { fetchBackend, relayBackendResponse, userServiceUrl } from "@/lib/server/backend";
import { clearSessionCookies, isSessionTokens, setSessionCookies } from "@/lib/server/session-cookies";

export async function POST() {
  const store = await cookies();
  const access = store.get("store_access")?.value;
  const refresh = store.get("store_refresh")?.value;
  if (!refresh) return Response.json({ detail: "Sign in to continue." }, { status: 401 });
  if (access) {
    const current = await fetchBackend(`${userServiceUrl}/auth/session`, { headers: { Authorization: `Bearer ${access}` } });
    if (current.status === 204) return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
    if (current.status !== 401 && current.status !== 403) return relayBackendResponse(current);
  }
  const response = await fetchBackend(`${userServiceUrl}/auth/refresh`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) await clearSessionCookies();
    return relayBackendResponse(response);
  }
  const tokens: unknown = await response.json().catch(() => null);
  if (!isSessionTokens(tokens)) return Response.json({ detail: "Invalid session response." }, { status: 502 });
  await setSessionCookies(tokens);
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
}
