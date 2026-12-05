import { forwardPaymentRequest } from "@/lib/server/payment-proxy";

export async function GET(): Promise<Response> {
  return forwardPaymentRequest("/payments", "GET");
}
