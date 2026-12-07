import { NextRequest } from "next/server";

import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function GET(request: NextRequest): Promise<Response> {
  const query = request.nextUrl.searchParams.toString();
  const response = await fetchBackend(`${productServiceUrl}/search/suggestions${query ? `?${query}` : ""}`);
  return relayBackendResponse(response);
}
