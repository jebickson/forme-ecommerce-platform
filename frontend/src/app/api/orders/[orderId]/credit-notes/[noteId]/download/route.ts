import { forwardOrderRequest } from "@/lib/server/order-proxy";

type RouteContext = { params: Promise<{ orderId: string; noteId: string }> };

export async function GET(_request: Request, context: RouteContext): Promise<Response> {
  const { orderId, noteId } = await context.params;
  return forwardOrderRequest(`/orders/${encodeURIComponent(orderId)}/credit-notes/${encodeURIComponent(noteId)}/download`, "GET");
}
