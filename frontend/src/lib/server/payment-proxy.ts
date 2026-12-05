import "server-only";

import { authenticatedBackendRequest } from "@/lib/server/auth";
import { paymentServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function forwardPaymentRequest(
  path: string,
  method: string,
  request?: Request,
): Promise<Response> {
  const headers = new Headers();
  const init: RequestInit = { method, headers };
  if (request) {
    const contentType = request.headers.get("content-type");
    if (contentType) headers.set("Content-Type", contentType);
    const idempotencyKey = request.headers.get("Idempotency-Key");
    if (idempotencyKey) headers.set("Idempotency-Key", idempotencyKey);
    if (method !== "GET" && method !== "HEAD" && method !== "DELETE") {
      init.body = await request.text();
    }
  }
  const response = await authenticatedBackendRequest(
    `${paymentServiceUrl}${path}`,
    init,
  );
  return relayBackendResponse(response);
}
