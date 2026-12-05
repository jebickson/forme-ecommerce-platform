import { forwardPaymentRequest } from "@/lib/server/payment-proxy";

export async function POST(request: Request): Promise<Response> {
  return forwardPaymentRequest("/payments/failure", "POST", request);
}
