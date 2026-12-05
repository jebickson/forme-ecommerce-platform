import { forwardOrderRequest } from "@/lib/server/order-proxy";

type RouteContext = { params: Promise<{ orderId: string }> };

export async function GET(
  _request: Request,
  context: RouteContext,
): Promise<Response> {
  const { orderId } = await context.params;
  return forwardOrderRequest(
    `/orders/${encodeURIComponent(orderId)}`,
    "GET",
  );
}
