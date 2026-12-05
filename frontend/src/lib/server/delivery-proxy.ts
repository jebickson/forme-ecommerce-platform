import "server-only";

import { authenticatedBackendRequest } from "@/lib/server/auth";
import { deliveryServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function forwardDeliveryRequest(path: string): Promise<Response> {
  const response = await authenticatedBackendRequest(
    `${deliveryServiceUrl}${path}`,
    { method: "GET" },
  );
  return relayBackendResponse(response);
}
