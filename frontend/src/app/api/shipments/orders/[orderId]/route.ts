import { forwardDeliveryRequest } from "@/lib/server/delivery-proxy";

type RouteContext = { params: Promise<{ orderId: string }> };

export async function GET(
  _request: Request,
  context: RouteContext,
): Promise<Response> {
  const { orderId } = await context.params;
  return forwardDeliveryRequest(
    `/shipments/orders/${encodeURIComponent(orderId)}`,
  );
}
