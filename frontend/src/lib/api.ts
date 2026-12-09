import type {
  Category,
  CreateOrderResponse,
  Order,
  OrderPage,
  Notification,
  NotificationPage,
  PaymentCheckout,
  PaymentResult,
  Product,
  ProductFilters,
  ProductPage,
  ShippingAddress,
  ShippingAddressInput,
  Shipment,
  RazorpayFailure,
  RazorpayVerification,
  User,
} from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let refreshing: Promise<boolean> | undefined;

function refreshBrowserSession() {
  if (refreshing) return refreshing;
  const rotate = () => fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" }).then((result) => result.status === 204);
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  refreshing = Promise.resolve(locks ? locks.request("jebicksonshop-session-refresh", rotate) : rotate())
    .catch(() => false)
    .finally(() => { refreshing = undefined; });
  return refreshing;
}

export async function apiFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    const request = {
      ...init,
      credentials: "same-origin" as const,
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    };
    response = await fetch(path, request);
    if (response.status === 401 && (init?.method ?? "GET").toUpperCase() === "GET"
      && path.startsWith("/api/") && typeof window !== "undefined") {
      if (await refreshBrowserSession()) response = await fetch(path, request);
      else if (path === "/api/auth/me") return null as T;
    }
  } catch {
    throw new ApiError("Unable to reach the storefront. Check your connection.", 0);
  }

  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const validationErrors = Array.isArray(body?.detail)
      ? (body.detail as { loc?: unknown[]; msg?: unknown }[])
          .map((issue) => {
            const field = typeof issue.loc?.at(-1) === "string" ? issue.loc.at(-1) as string : "request";
            const label = ({ category: "Topic", subject: "Subject", message: "Message", order_id: "Linked order" } as Record<string, string>)[field] ?? "Request";
            const message = typeof issue.msg === "string" ? issue.msg : "is invalid";
            return `${label}: ${message}`;
          })
          .slice(0, 3)
          .join(". ")
      : null;
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : typeof body?.message === "string"
          ? body.message
        : validationErrors
          ? `Please check the submitted details. ${validationErrors}.`
          : path.startsWith("/api/cart")
            ? (response.status === 422
              ? "The cart could not accept that product or quantity."
              : "The cart service could not complete the request. Check your bag before retrying.")
            : "Something went wrong. Please try again.";
    throw new ApiError(detail, response.status);
  }
  return body as T;
}

export function getProducts(filters: ProductFilters = {}, signal?: AbortSignal): Promise<ProductPage> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (Array.isArray(value)) {
      for (const item of value) params.append(key, item);
    } else if (value !== undefined && value !== "") {
      params.set(key, String(value));
    }
  }
  const query = params.size ? `?${params.toString()}` : "";
  return apiFetch<ProductPage>(`/api/products${query}`, { signal });
}

export type SearchSuggestions = {
  products: { id: string; name: string; price: string; image_url: string | null }[];
  trending: { query: string; count: number }[];
};

export function getSearchSuggestions(query: string, signal?: AbortSignal): Promise<SearchSuggestions> {
  return apiFetch<SearchSuggestions>(`/api/search/suggestions?q=${encodeURIComponent(query)}`, { signal });
}

export function getProduct(id: string): Promise<Product> {
  return apiFetch<Product>(`/api/products/${encodeURIComponent(id)}`);
}

export function getCategories(): Promise<Category[]> {
  return apiFetch<Category[]>("/api/categories");
}

export function getAddresses(): Promise<ShippingAddress[]> {
  return apiFetch<ShippingAddress[]>("/api/addresses");
}

export function createAddress(
  values: ShippingAddressInput,
): Promise<ShippingAddress> {
  return apiFetch<ShippingAddress>("/api/addresses", {
    method: "POST",
    body: JSON.stringify(values),
  });
}

export function updateAddress(
  id: string,
  values: Partial<ShippingAddressInput>,
): Promise<ShippingAddress> {
  return apiFetch<ShippingAddress>(`/api/addresses/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify(values),
  });
}

export function deleteAddress(id: string): Promise<null> {
  return apiFetch<null>(`/api/addresses/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function getOrders(): Promise<OrderPage> {
  return apiFetch<OrderPage>("/api/orders");
}

export function getOrder(orderId: string): Promise<Order> {
  return apiFetch<Order>(`/api/orders/${encodeURIComponent(orderId)}`);
}

export function getOrderShipment(orderId: string): Promise<Shipment> {
  return apiFetch<Shipment>(
    `/api/shipments/orders/${encodeURIComponent(orderId)}`,
  );
}

export function getNotifications(
  limit = 50,
): Promise<NotificationPage> {
  return apiFetch<NotificationPage>(`/api/notifications?limit=${limit}`);
}

export function markNotificationRead(
  notificationId: string,
): Promise<Notification> {
  return apiFetch<Notification>(
    `/api/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: "PATCH" },
  );
}

export function markAllNotificationsRead(): Promise<{ updated_count: number }> {
  return apiFetch<{ updated_count: number }>("/api/notifications/read-all", {
    method: "POST",
  });
}

export function cancelOrder(orderId: string): Promise<Order> {
  return apiFetch<Order>(
    `/api/orders/${encodeURIComponent(orderId)}/cancel`,
    { method: "POST" },
  );
}

export function createOrder(
  addressId: string,
  idempotencyKey: string,
  couponCode?: string | null,
  expectedDiscount?: string,
): Promise<CreateOrderResponse> {
  return apiFetch<CreateOrderResponse>("/api/orders", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ address_id: addressId, coupon_code: couponCode || undefined, expected_discount: couponCode ? expectedDiscount : undefined }),
  });
}

export function startPaymentCheckout(
  orderId: string,
  idempotencyKey: string,
): Promise<PaymentCheckout> {
  return apiFetch<PaymentCheckout>(
    `/api/payments/orders/${encodeURIComponent(orderId)}/checkout`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
    },
  );
}

export function verifyPayment(
  values: RazorpayVerification,
): Promise<PaymentResult> {
  return apiFetch<PaymentResult>("/api/payments/verify", {
    method: "POST",
    body: JSON.stringify(values),
  });
}

export function recordPaymentFailure(
  values: RazorpayFailure,
): Promise<PaymentResult> {
  return apiFetch<PaymentResult>("/api/payments/failure", {
    method: "POST",
    body: JSON.stringify(values),
  });
}

export function getCurrentUser(): Promise<User | null> {
  return apiFetch<User | null>("/api/auth/me");
}

export function useCurrentUserQueryOptions() {
  return {
    queryKey: ["current-user"] as const,
    queryFn: getCurrentUser,
    enabled: useIsClient(),
    retry: false as const,
    staleTime: 30_000,
  };
}
