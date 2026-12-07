import { fetchBackend, relayBackendResponse, userServiceUrl } from "@/lib/server/backend";
import { clearSessionCookies } from "@/lib/server/session-cookies";

export async function POST(request: Request) {
  const type = request.headers.get("content-type")?.split(";")[0].trim();
  if (type !== "application/json") {
    return Response.json({ detail: "Send the request as JSON." }, { status: 415 });
  }
  const body = await request.text();
  if (body.length > 4096) {
    return Response.json({ detail: "Password recovery request is too large." }, { status: 413 });
  }
  const response = await fetchBackend(`${userServiceUrl}/auth/password-reset/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
  });
  if (response.ok) await clearSessionCookies();
  return relayBackendResponse(response);
}
