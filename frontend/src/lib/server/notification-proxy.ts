import "server-only";

import { authenticatedBackendRequest } from "@/lib/server/auth";
import { notificationServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function forwardNotificationRequest(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const response = await authenticatedBackendRequest(
    `${notificationServiceUrl}${path}`,
    init,
  );
  return relayBackendResponse(response);
}
