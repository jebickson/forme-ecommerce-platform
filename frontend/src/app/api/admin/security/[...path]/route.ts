import { authorizeAdmin, authenticatedBackendRequest } from "@/lib/server/auth";
import { relayBackendResponse, userServiceUrl } from "@/lib/server/backend";
import { readBody } from "@/lib/server/request-body";

const routes = new Map([
  ["GET events", "events"], ["GET mfa", "mfa"], ["POST mfa/setup", "mfa/setup"],
  ["POST mfa/confirm", "mfa/confirm"], ["DELETE mfa", "mfa"],
]);

async function relay(request: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;
  const { path } = await params;
  const route = routes.get(`${request.method} ${path.join("/")}`);
  if (!route) return Response.json({ detail: "Resource not found." }, { status: 404 });
  const query = route === "events" ? new URL(request.url).search : "";
  const init: RequestInit = { method: request.method };
  if (request.method !== "GET") {
    init.headers = { "Content-Type": "application/json" };
    const body = await readBody(request, 8192);
    if (body === null) {
      return Response.json({ detail: "Request body is too large." }, { status: 413 });
    }
    init.body = body;
  }
  return relayBackendResponse(await authenticatedBackendRequest(`${userServiceUrl}/admin/security/${route}${query}`, init));
}

export const GET = relay;
export const POST = relay;
export const DELETE = relay;
