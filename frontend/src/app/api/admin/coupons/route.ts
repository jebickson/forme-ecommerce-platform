import { forwardOrderRequest } from "@/lib/server/order-proxy";

export function GET(request: Request) {
  return forwardOrderRequest(`/admin/coupons${new URL(request.url).search}`, "GET");
}

export function POST(request: Request) {
  return forwardOrderRequest("/admin/coupons", "POST", request);
}
