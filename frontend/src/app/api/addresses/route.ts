import { forwardOrderRequest } from "@/lib/server/order-proxy";

export async function GET(): Promise<Response> {
  return forwardOrderRequest("/addresses", "GET");
}

export async function POST(request: Request): Promise<Response> {
  return forwardOrderRequest("/addresses", "POST", request);
}
