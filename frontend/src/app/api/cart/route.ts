import { forwardCartRequest } from "@/lib/server/cart-proxy";

export async function GET(): Promise<Response> {
  return forwardCartRequest("", "GET");
}

export async function DELETE(): Promise<Response> {
  return forwardCartRequest("", "DELETE");
}
