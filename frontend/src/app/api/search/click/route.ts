import { NextRequest } from "next/server";

import { fetchBackend, productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

export async function POST(request: NextRequest): Promise<Response> {
  const response = await fetchBackend(`${productServiceUrl}/search/click`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: await request.text(),
  });
  return relayBackendResponse(response);
}
