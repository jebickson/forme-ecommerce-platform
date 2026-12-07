import { forwardOrderRequest } from "@/lib/server/order-proxy";

export async function GET(_request: Request, context: { params: Promise<{ orderId: string }> }) {
  const { orderId } = await context.params;
  return forwardOrderRequest(`/orders/${encodeURIComponent(orderId)}/after-sales`, "GET");
}
