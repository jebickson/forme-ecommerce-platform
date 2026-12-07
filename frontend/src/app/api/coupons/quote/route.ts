import { forwardOrderRequest } from "@/lib/server/order-proxy";

export function POST(request: Request) {
  return forwardOrderRequest("/coupons/quote", "POST", request);
}
