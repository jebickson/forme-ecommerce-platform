import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

type RouteParams = { params: Promise<{ id: string }> };

export async function GET(
  _request: Request,
  context: RouteParams,
): Promise<Response> {
  const { id } = await context.params;
  const response = await fetchBackend(
    `${productServiceUrl}/categories/${encodeURIComponent(id)}`,
  );
  return relayBackendResponse(response);
}
