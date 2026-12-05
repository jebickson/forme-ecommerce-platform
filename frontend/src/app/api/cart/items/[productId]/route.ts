import { forwardCartRequest } from "@/lib/server/cart-proxy";

type RouteContext = { params: Promise<{ productId: string }> };

export async function PUT(
  request: Request,
  context: RouteContext,
): Promise<Response> {
  const { productId } = await context.params;
  return forwardCartRequest(
    `/items/${encodeURIComponent(productId)}`,
    "PUT",
    request,
  );
}

export async function DELETE(
  _request: Request,
  context: RouteContext,
): Promise<Response> {
  const { productId } = await context.params;
  return forwardCartRequest(
    `/items/${encodeURIComponent(productId)}`,
    "DELETE",
  );
}
