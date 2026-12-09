import { authenticatedBackendRequest } from "@/lib/server/auth";
import { relayBackendResponse, userServiceUrl } from "@/lib/server/backend";

export async function DELETE(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id)) {
    return Response.json({ detail: "Session not found." }, { status: 404 });
  }
  return relayBackendResponse(await authenticatedBackendRequest(`${userServiceUrl}/auth/sessions/${id}`, { method: "DELETE" }));
}
