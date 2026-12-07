import { forwardOrderRequest } from "@/lib/server/order-proxy";

export async function GET(_: Request, context: { params: Promise<{ orderId: string; action: string }> }) {
  const { orderId, action } = await context.params;
  if (action !== "eligibility") return new Response(null, { status: 404 });
  return forwardOrderRequest(`/orders/${encodeURIComponent(orderId)}/after-sales/eligibility`, "GET");
}

export async function POST(request: Request, context: { params: Promise<{ orderId: string; action: string }> }) {
  const { orderId, action } = await context.params;
  if (action !== "cancel" && action !== "return") {
    return Response.json({ detail: "Unknown order action." }, { status: 404 });
  }
  return forwardOrderRequest(`/orders/${encodeURIComponent(orderId)}/after-sales/${action}`, "POST", request);
}
