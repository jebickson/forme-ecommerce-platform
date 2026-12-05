import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function GET(request: Request): Promise<Response> {
  const query = new URL(request.url).search;
  const response = await fetchBackend(
    `${productServiceUrl}/categories${query}`,
  );
  return relayBackendResponse(response);
}
