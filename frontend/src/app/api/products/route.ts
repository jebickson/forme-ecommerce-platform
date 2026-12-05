import { NextRequest } from "next/server";

import {
  productServiceUrl,
  fetchBackend,
  relayBackendResponse,
} from "@/lib/server/backend";

export async function GET(request: NextRequest): Promise<Response> {
  const query = request.nextUrl.searchParams.toString();
  const response = await fetchBackend(
    `${productServiceUrl}/products${query ? `?${query}` : ""}`,
  );
  return relayBackendResponse(response);
}
