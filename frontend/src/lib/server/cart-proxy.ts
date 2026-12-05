import "server-only";

import { authenticatedBackendRequest } from "@/lib/server/auth";
import { cartServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function forwardCartRequest(
  path: string,
  method: string,
  request?: Request,
): Promise<Response> {
  const init: RequestInit = { method };
  if (request) {
    init.headers = { "Content-Type": "application/json" };
    init.body = await request.text();
  }

  const response = await authenticatedBackendRequest(
    `${cartServiceUrl}/cart${path}`,
    init,
  );
  return relayBackendResponse(response);
}
