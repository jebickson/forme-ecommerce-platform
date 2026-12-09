import { authenticatedBackendRequest } from "@/lib/server/auth";
import { relayBackendResponse, userServiceUrl } from "@/lib/server/backend";

export async function GET() {
  return relayBackendResponse(await authenticatedBackendRequest(`${userServiceUrl}/auth/sessions`));
}
