import { forwardCartRequest } from "@/lib/server/cart-proxy";

export async function POST(request: Request): Promise<Response> {
  return forwardCartRequest("/merge", "POST", request);
}
