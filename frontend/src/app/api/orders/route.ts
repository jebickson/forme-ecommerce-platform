import { forwardOrderRequest } from "@/lib/server/order-proxy";

export async function GET(request: Request): Promise<Response> {
  const query = new URL(request.url).search;
  return forwardOrderRequest(`/orders${query}`, "GET");
}

export async function POST(request: Request): Promise<Response> {
  return forwardOrderRequest("/orders", "POST", request);
}
