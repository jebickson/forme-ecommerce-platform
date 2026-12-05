import { forwardOrderRequest } from "@/lib/server/order-proxy";

type RouteContext = { params: Promise<{ addressId: string }> };

export async function PUT(
  request: Request,
  context: RouteContext,
): Promise<Response> {
  const { addressId } = await context.params;
  return forwardOrderRequest(
    `/addresses/${encodeURIComponent(addressId)}`,
    "PUT",
    request,
  );
}

export async function DELETE(
  _request: Request,
  context: RouteContext,
): Promise<Response> {
  const { addressId } = await context.params;
  return forwardOrderRequest(
    `/addresses/${encodeURIComponent(addressId)}`,
    "DELETE",
  );
}
