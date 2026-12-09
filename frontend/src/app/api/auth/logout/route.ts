import { clearSessionCookies } from "@/lib/server/session-cookies";
import { cookies } from "next/headers";
import { fetchBackend, relayBackendResponse, userServiceUrl } from "@/lib/server/backend";

export async function POST(): Promise<Response> {
  const store = await cookies();
  const access = store.get("store_access")?.value;
  const refresh = store.get("store_refresh")?.value;
  const headers = new Headers({ "Content-Type": "application/json" });
  if (access) headers.set("Authorization", `Bearer ${access}`);
  const response = access || refresh ? await fetchBackend(`${userServiceUrl}/auth/logout`, {
    method: "POST", headers, body: refresh ? JSON.stringify({ refresh_token: refresh }) : undefined,
  }) : new Response(null, { status: 204 });
  await clearSessionCookies();
  if (!response.ok && response.status !== 401) return relayBackendResponse(response);
  return Response.json({ message: "Signed out on this device." });
}
