export type Category = {
  id: string;
  parent_id?: string | null;
  name: string;
  description: string | null;
  image_url: string | null;
  created_at: string;
  updated_at: string;
};

export type Product = {
  id: string;
  category_id: string | null;
  name: string;
  description: string | null;
  sku: string;
  price: string;
  compare_at_price?: string | null;
  is_active?: boolean;
  is_published?: boolean;
  stock_quantity: number;
  low_stock_threshold?: number;
  rating_average?: number | null;
  rating_count?: number | null;
  image_urls: string[];
  tags: string[];
  attributes: Record<string, string>;
  created_at: string;
  updated_at: string;
};

export type ProductPage = {
  items: Product[];
  total: number;
  offset: number;
  limit: number;
  facets?: {
    categories?: { id: string; name: string; parent_id: string | null; count: number }[];
    ratings?: { rating: number; count: number }[];
    availability?: { in_stock: number; out_of_stock: number };
    discounted?: number;
    price?: { minimum: string | null; maximum: string | null };
  };
};

export type CartLine = {
  product: Product;
  quantity: number;
  is_available: boolean;
  line_subtotal: string;
};

export type CartResponse = {
  items: CartLine[];
  subtotal: string;
  item_count: number;
  currency: "INR";
};

export type ShippingAddress = {
  id: string;
  recipient_name: string;
  phone: string;
  address_line1: string;
  address_line2: string | null;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  is_default: boolean;
  created_at: string;
  updated_at: string;
};

export type ShippingAddressInput = Omit<
  ShippingAddress,
  "id" | "created_at" | "updated_at"
>;

export type OrderStatus =
  | "reservation_pending"
  | "pending_payment"
  | "cancellation_pending"
  | "expiry_pending"
  | "cancelled"
  | "expired"
  | "reservation_failed"
  | "paid";

export type OrderItem = {
  product_id: string;
  product_name: string;
  sku: string;
  image_url: string | null;
  unit_price: string;
  quantity: number;
  line_subtotal: string;
};

export type OrderStatusEvent = {
  status: OrderStatus;
  note: string;
  created_at: string;
};

export type ShipmentStatus =
  | "Processing"
  | "Packed"
  | "Shipped"
  | "Out for Delivery"
  | "Delivered"
  | "Cancelled";

export type ShipmentStatusEvent = {
  status: ShipmentStatus;
  note: string;
  created_at: string;
};

export type Shipment = {
  id: string;
  order_id: string;
  order_number: string;
  tracking_number: string;
  status: ShipmentStatus;
  currency: "INR";
  subtotal: string;
  shipping_address: Omit<
    ShippingAddress,
    "id" | "is_default" | "created_at" | "updated_at"
  >;
  estimated_delivery_at: string;
  status_history: ShipmentStatusEvent[];
  created_at: string;
  updated_at: string;
};

export type Notification = {
  id: string;
  event_type:
    | "review.approved.v1"
    | "review.responded.v1"
    | "account.registered.v1"
    | "order.confirmed.v1"
    | "order.cancelled.v1"
    | "return.requested.v1"
    | "return.approved.v1"
    | "return.rejected.v1"
    | "refund.initiated.v1"
    | "refund.completed.v1"
    | "refund.failed.v1"
    | "payment.completed.v1"
    | "payment.failed.v1"
    | "shipment.created.v1"
    | "shipment.status_changed.v1"
    | `support.ticket.${"created" | "reply" | "resolved" | "reopened" | "customer_reply" | "new" | "staff_reopened" | "assigned" | "urgent" | "closed" | "status_changed"}.v1`
    | `inventory.product.${"back_in_stock" | "low_stock" | "out_of_stock"}.v1`;
  title: string;
  message: string;
  data: Record<string, string | number>;
  read_at: string | null;
  created_at: string;
};

export type NotificationPage = {
  items: Notification[];
  total: number;
  unread_count: number;
  offset: number;
  limit: number;
};

export type Order = {
  id: string;
  order_number: string;
  status: OrderStatus;
  currency: "INR";
  subtotal: string;
  coupon_code?: string | null;
  discount_amount?: string;
  shipping_address: Omit<ShippingAddress, "id" | "is_default" | "created_at" | "updated_at">;
  reservation_expires_at: string;
  failure_reason: string | null;
  payment_reference: string | null;
  items: OrderItem[];
  status_history: OrderStatusEvent[];
  created_at: string;
  updated_at: string;
};

export type OrderPage = {
  items: Order[];
  total: number;
  offset: number;
  limit: number;
};

export type CreateOrderResponse = {
  order: Order;
  cart_cleared: boolean;
};

export type PaymentCheckout = {
  payment_id: string;
  order_id: string;
  order_number: string;
  gateway_order_id: string;
  key_id: string;
  amount_paise: number;
  currency: "INR";
  reservation_expires_at: string;
};

export type PaymentResult = {
  payment_id: string;
  order_id: string;
  status: "paid" | "failed" | "refund_pending" | "refunded";
  amount_paise: number;
  currency: "INR";
  message: string;
};

export type RazorpayVerification = {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
};

export type RazorpayFailure = {
  razorpay_order_id: string;
  razorpay_payment_id: string;
};

export type User = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  updated_at: string;
};

export type ProductFilters = {
  q?: string;
  category_id?: string;
  subcategory_id?: string;
  min_price?: string;
  max_price?: string;
  min_rating?: number;
  availability?: "in_stock" | "out_of_stock";
  discounted?: boolean;
  sort?: "relevance" | "price_asc" | "price_desc" | "newest" | "popularity" | "rating";
  attribute?: string[];
  offset?: number;
  limit?: number;
};
