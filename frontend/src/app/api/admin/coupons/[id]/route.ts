import { forwardOrderRequest } from "@/lib/server/order-proxy";

export async function PUT(request: Request, { params }: RouteContext<"/api/admin/coupons/[id]">) {
  const { id } = await params;
  if (!/^[a-f0-9-]{36}$/i.test(id)) return new Response(null, { status: 404 });
  return forwardOrderRequest(`/admin/coupons/${id}`, "PUT", request);
}
