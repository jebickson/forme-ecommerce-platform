import { authorizeAdmin } from "@/lib/server/auth";
import {
  cartServiceUrl,
  deliveryServiceUrl,
  fetchBackend,
  notificationServiceUrl,
  orderServiceUrl,
  paymentServiceUrl,
  productServiceUrl,
  userServiceUrl,
} from "@/lib/server/backend";

const services = [
  ["User Service", userServiceUrl],
  ["Product Service", productServiceUrl],
  ["Cart Service", cartServiceUrl],
  ["Order Service", orderServiceUrl],
  ["Payment Service", paymentServiceUrl],
  ["Delivery Service", deliveryServiceUrl],
  ["Notification Service", notificationServiceUrl],
] as const;

export async function GET(): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) return authorization.response;

  const results = await Promise.all(
    services.map(async ([name, baseUrl]) => {
      const response = await fetchBackend(`${baseUrl}/health`);
      return {
        name,
        status: response.ok ? "healthy" : "unavailable",
        http_status: response.status,
      };
    }),
  );
  return Response.json({ services: results });
}
