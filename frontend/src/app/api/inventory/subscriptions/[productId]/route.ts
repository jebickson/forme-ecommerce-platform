import { authenticatedBackendRequest } from "@/lib/server/auth";
import { productServiceUrl, relayBackendResponse } from "@/lib/server/backend";

type SubscriptionContext = { params: Promise<{ productId: string }> };

async function relay(request: Request, context: SubscriptionContext) {
  const { productId } = await context.params;
  if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(productId)) {
    return Response.json({ detail: "Invalid product ID." }, { status: 400 });
  }
  const response = await authenticatedBackendRequest(
    `${productServiceUrl}/inventory/subscriptions/${encodeURIComponent(productId)}`,
    { method: request.method },
  );
  const relayed = await relayBackendResponse(response);
  relayed.headers.set("Cache-Control", "private, no-store");
  return relayed;
}

export { relay as GET, relay as POST, relay as DELETE };
