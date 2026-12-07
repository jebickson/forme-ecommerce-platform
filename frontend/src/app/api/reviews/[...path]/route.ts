import { authenticatedBackendRequest } from "@/lib/server/auth";
import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

async function forward(request: Request, { params }: RouteContext<"/api/reviews/[...path]">) {
  const { path } = await params;
  if (!path.every((part) => /^[a-z0-9-]+$/i.test(part))) return new Response(null, { status: 404 });
  const url = `${productServiceUrl}/reviews/${path.join("/")}${new URL(request.url).search}`;
  const init: RequestInit = { method: request.method };
  if (["POST", "PUT", "PATCH"].includes(request.method)) {
    if (request.headers.get("content-type")?.split(";")[0] !== "application/json") {
      return new Response(null, { status: 415 });
    }
    init.headers = { "Content-Type": "application/json" };
    init.body = await request.text();
  }
  const publicRequest = request.method === "GET" && path[0] === "products";
  return relayBackendResponse(await (publicRequest ? fetchBackend(url, init) : authenticatedBackendRequest(url, init)));
}

export { forward as GET, forward as POST, forward as PUT, forward as DELETE, forward as PATCH };
