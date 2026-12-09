import { fetchBackend, relayBackendResponse, userServiceUrl } from "@/lib/server/backend";
import { readBody } from "@/lib/server/request-body";

export async function POST(request: Request) {
  const type = request.headers.get("content-type")?.split(";")[0].trim();
  if (type !== "application/json") {
    return Response.json({ detail: "Send the request as JSON." }, { status: 415 });
  }
  const body = await readBody(request, 4096);
  if (body === null) {
    return Response.json({ detail: "Password recovery request is too large." }, { status: 413 });
  }
  const response = await fetchBackend(`${userServiceUrl}/auth/password-reset/request`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
  });
  return relayBackendResponse(response);
}
