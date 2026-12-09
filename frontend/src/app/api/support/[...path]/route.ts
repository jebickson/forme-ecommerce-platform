import { cookies } from "next/headers";
import { supportServiceUrl, fetchBackend, relayBackendResponse } from "@/lib/server/backend";
import { readBody } from "@/lib/server/request-body";

type Context = { params: Promise<{ path: string[] }> };
const allowed = new Set(["faqs", "tickets", "rating", "messages", "attachments"]);

async function relay(request: Request, context: Context): Promise<Response> {
  const { path } = await context.params;
  if (!path.length || !allowed.has(path[0])) return Response.json({ detail: "Support endpoint not found." }, { status: 404 });
  const cookieStore = await cookies();
  const token = cookieStore.get("store_access")?.value;
  if (path[0] !== "faqs" && !token) return Response.json({ detail: "Sign in to continue." }, { status: 401 });
  const suffix = path.map(encodeURIComponent).join("/");
  const query = new URL(request.url).search;
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const init: RequestInit = { method: request.method, headers };
  if (request.method !== "GET" && request.method !== "HEAD") {
    const maxSize = path.length === 3 && path[0] === "tickets" && path[2] === "attachments" ? 6 * 1024 * 1024 : 256 * 1024;
    const body = await readBody(request, maxSize);
    if (!body) return Response.json({ detail: "Request body is too large." }, { status: 413 });
    init.body = body;
  }
  // Customer routes are mounted below /support in FastAPI. Keep the public
  // frontend proxy path (/api/support/...) aligned with that backend prefix.
  const response = await fetchBackend(`${supportServiceUrl}/support/${suffix}${query}`, init);
  return relayBackendResponse(response);
}

export const GET = relay;
export const POST = relay;
export const PATCH = relay;
