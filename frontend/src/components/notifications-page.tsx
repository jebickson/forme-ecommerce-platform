"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bell, Check, CheckCheck } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  useCurrentUserQueryOptions,
} from "@/lib/api";
import type { NotificationPage as NotificationPageData } from "@/lib/types";

const eventLabels: Record<string, string> = {
  "review.approved.v1": "Review",
  "review.responded.v1": "Review",
  "account.registered.v1": "Account",
  "order.confirmed.v1": "Order",
  "order.cancelled.v1": "Order",
  "return.requested.v1": "Return",
  "return.approved.v1": "Return",
  "return.rejected.v1": "Return",
  "refund.initiated.v1": "Refund",
  "refund.completed.v1": "Refund",
  "refund.failed.v1": "Refund",
  "payment.completed.v1": "Payment",
  "payment.failed.v1": "Payment",
  "shipment.created.v1": "Shipping",
  "shipment.status_changed.v1": "Shipping",
};

function displayDate(value: string) {
  return `${value.slice(0, 10)} · ${value.slice(11, 16)} UTC`;
}

export function NotificationsPage() {
  const queryClient = useQueryClient();
  const userQuery = useQuery(useCurrentUserQueryOptions());
  const user = userQuery.data;
  const queryKey = ["notifications", user?.id, "inbox"] as const;
  const notificationsQuery = useQuery({
    queryKey,
    queryFn: () => getNotifications(50),
    enabled: Boolean(user),
    refetchInterval: 10_000,
    retry: false,
  });
  const markRead = useMutation({
    mutationFn: markNotificationRead,
    onSuccess: (notification) => {
      queryClient.setQueryData<NotificationPageData>(queryKey, (current) => {
        if (!current) return current;
        const wasUnread = current.items.some(
          (item) => item.id === notification.id && item.read_at === null,
        );
        return {
          ...current,
          unread_count: Math.max(
            0,
            current.unread_count - (wasUnread ? 1 : 0),
          ),
          items: current.items.map((item) =>
            item.id === notification.id ? notification : item,
          ),
        };
      });
      void queryClient.invalidateQueries({ queryKey: ["notifications", user?.id, "bell"] });
    },
    onError: (error) => toast.error(error.message),
  });
  const markAllRead = useMutation({
    mutationFn: markAllNotificationsRead,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
      toast.success("All notifications marked as read.");
    },
    onError: (error) => toast.error(error.message),
  });

  if (userQuery.isPending) {
    return (
      <div className="page-container max-w-4xl py-10 sm:py-14">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-8 h-10 w-64" />
        <Skeleton className="h-28 rounded-[24px]" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="page-container max-w-4xl py-10 sm:py-14">
        <SectionHeading
          description="Sign in to see updates about your account, orders and deliveries."
          eyebrow="Your account"
          title="Notifications"
        />
        <EmptyState
          action={
            <Button className="rounded-full" nativeButton={false} render={<Link href="/login" />}>
              Sign in <ArrowRight className="size-4" />
            </Button>
          }
          description="Your personal updates will be waiting here."
          title="Sign in to view notifications"
        />
      </div>
    );
  }

  if (notificationsQuery.isPending) {
    return (
      <div className="page-container max-w-4xl py-10 sm:py-14">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-8 h-10 w-64" />
        <div className="grid gap-3">
          <Skeleton className="h-28 rounded-[24px]" />
          <Skeleton className="h-28 rounded-[24px]" />
          <Skeleton className="h-28 rounded-[24px]" />
        </div>
      </div>
    );
  }

  if (notificationsQuery.isError) {
    return (
      <div className="page-container max-w-4xl py-10 sm:py-14">
        <SectionHeading
          description="Updates about your account, orders and deliveries."
          eyebrow="Your account"
          title="Notifications"
        />
        <EmptyState
          action={
            <Button
              className="rounded-full"
              onClick={() => void notificationsQuery.refetch()}
              variant="outline"
            >
              Try again
            </Button>
          }
          description={notificationsQuery.error.message}
          error
          title="Notifications unavailable"
        />
      </div>
    );
  }

  const notifications = notificationsQuery.data.items;
  return (
    <div className="page-container max-w-4xl py-10 sm:py-14">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-5">
        <SectionHeading
          description="Thoughtful updates about your account, orders and deliveries."
          eyebrow="Your account"
          title="Notifications"
        />
        {notificationsQuery.data.unread_count > 0 && (
          <Button
            className="rounded-full"
            disabled={markAllRead.isPending}
            onClick={() => markAllRead.mutate()}
            variant="outline"
          >
            <CheckCheck className="size-4" />
            Mark all read
          </Button>
        )}
      </div>

      {notifications.length === 0 ? (
        <EmptyState
          description="We’ll let you know when there’s something new about your JebicksonShop account."
          title="You’re all caught up"
        />
      ) : (
        <div className="grid gap-3">
          {notifications.map((notification) => {
            const orderId = notification.data.order_id;
            const productId = notification.data.product_id;
            const isInventory = notification.event_type.startsWith("inventory.product.");
            const inventoryHref = isInventory
              ? notification.event_type === "inventory.product.back_in_stock.v1" && typeof productId === "string"
                ? `/products/${encodeURIComponent(productId)}`
                : "/admin/inventory"
              : null;
            const isSupport = notification.event_type.startsWith("support.ticket.");
            const ticketId = notification.data.ticket_id;
            const staffEvent = ["customer_reply", "new", "staff_reopened", "assigned", "urgent"].some(
              (kind) => notification.event_type === `support.ticket.${kind}.v1`,
            );
            const supportHref = isSupport && typeof ticketId === "string"
              ? `${staffEvent ? "/admin/support" : "/support"}?ticket=${encodeURIComponent(ticketId)}`
              : null;
            const productHref = typeof productId === "string" ? `/products/${encodeURIComponent(productId)}#reviews` : null;
            const destination = supportHref ?? inventoryHref ?? productHref ?? (typeof orderId === "string" ? `/orders/${encodeURIComponent(orderId)}` : null);
            return (
              <article
                className={`rounded-[22px] border p-5 transition sm:p-6 ${
                  notification.read_at
                    ? "border-border bg-card"
                    : "border-primary/25 bg-accent/35"
                }`}
                key={notification.id}
              >
                <div className="flex items-start gap-4">
                  <span className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-background text-primary shadow-sm">
                    <Bell aria-hidden="true" className="size-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-medium">{notification.title}</h2>
                      <Badge variant="outline">{isSupport ? "Support" : isInventory ? "Inventory" : eventLabels[notification.event_type] ?? "Update"}</Badge>
                      {!notification.read_at && (
                        <span className="size-1.5 rounded-full bg-primary" aria-label="Unread" />
                      )}
                    </div>
                    <p className="mt-2 text-sm leading-6 text-muted-foreground">
                      {notification.message}
                    </p>
                    <p className="mt-3 text-xs text-muted-foreground">
                      {displayDate(notification.created_at)}
                    </p>
                    <div className="mt-4 flex flex-wrap gap-2">
                      {destination && (
                        <Button
                          className="h-9 rounded-full"
                          nativeButton={false}
                          onClick={() => {
                            if (!notification.read_at) markRead.mutate(notification.id);
                          }}
                          render={<Link href={destination} />}
                          size="sm"
                          variant="outline"
                        >
                          {supportHref ? "View ticket" : inventoryHref ? (inventoryHref === "/admin/inventory" ? "View inventory" : "View product") : productHref ? "View reviews" : "View order"} <ArrowRight className="size-3.5" />
                        </Button>
                      )}
                      {!notification.read_at && (
                        <Button
                          className="h-9 rounded-full"
                          disabled={markRead.isPending}
                          onClick={() => markRead.mutate(notification.id)}
                          size="sm"
                          variant="ghost"
                        >
                          <Check className="size-3.5" /> Mark read
                        </Button>
                      )}
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
