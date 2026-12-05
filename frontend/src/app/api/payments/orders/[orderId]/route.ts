import { forwardPaymentRequest } from "@/lib/server/payment-proxy";

type RouteContext = { params: Promise<{ orderId: string }> };

export async function GET(
  _request: Request,
  context: RouteContext,
): Promise<Response> {
  const { orderId } = await context.params;
  return forwardPaymentRequest(
    `/payments/orders/${encodeURIComponent(orderId)}`,
    "GET",
  );
}
