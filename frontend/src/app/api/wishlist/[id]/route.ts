import { authenticatedBackendRequest } from "@/lib/server/auth";
import { relayBackendResponse, userServiceUrl } from "@/lib/server/backend";

async function update(request: Request, { params }: RouteContext<"/api/wishlist/[id]">) {
  const { id } = await params;
  if (!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id)) {
    return Response.json({ detail: "Invalid product ID." }, { status: 422 });
  }
  const response = await authenticatedBackendRequest(`${userServiceUrl}/wishlist/${id}`, {
    method: request.method,
  });
  return response.status === 204 ? new Response(null, { status: 204 }) : relayBackendResponse(response);
}

export { update as PUT, update as DELETE };
