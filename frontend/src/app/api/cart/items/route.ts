import { forwardCartRequest } from "@/lib/server/cart-proxy";

export async function POST(request: Request): Promise<Response> {
  return forwardCartRequest("/items", "POST", request);
}
