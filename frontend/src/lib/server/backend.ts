import "server-only";

export const userServiceUrl =
  process.env.USER_SERVICE_URL ?? "http://localhost:8001";
export const productServiceUrl =
  process.env.PRODUCT_SERVICE_URL ?? "http://localhost:8002";
export const cartServiceUrl =
  process.env.CART_SERVICE_URL ?? "http://localhost:8003";
export const orderServiceUrl =
  process.env.ORDER_SERVICE_URL ?? "http://localhost:8004";
export const paymentServiceUrl =
  process.env.PAYMENT_SERVICE_URL ?? "http://localhost:8005";
export const deliveryServiceUrl =
  process.env.DELIVERY_SERVICE_URL ?? "http://localhost:8006";
export const notificationServiceUrl =
  process.env.NOTIFICATION_SERVICE_URL ?? "http://localhost:8007";
export const supportServiceUrl =
  process.env.SUPPORT_SERVICE_URL ?? "http://localhost:8008";

export async function fetchBackend(
  url: string,
  init: RequestInit = {},
): Promise<Response> {
  try {
    return await fetch(url, {
      ...init,
      cache: "no-store",
      signal: init.signal ? AbortSignal.any([init.signal, AbortSignal.timeout(10_000)]) : AbortSignal.timeout(10_000),
    });
  } catch (error) {
    console.error(
      "Backend request failed",
      error instanceof Error ? error.message : "Unknown network error",
    );
    return Response.json(
      { detail: "A backend service is temporarily unavailable." },
      { status: 503 },
    );
  }
}

export async function relayBackendResponse(
  response: Response,
): Promise<Response> {
  if (response.status === 204 || response.status === 205) {
    return new Response(null, { status: response.status });
  }

  const contentType = response.headers.get("content-type");
  return new Response(await response.arrayBuffer(), {
    status: response.status,
    headers: contentType ? { "content-type": contentType } : undefined,
  });
}
