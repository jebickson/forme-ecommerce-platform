"use client";

import { AdminResourceTable } from "@/components/admin-resource-table";
import type { AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";

type AdminEmailDelivery = {
  id: string;
  event_id: string;
  user_id: string;
  notification_id: string;
  event_type: string;
  title: string;
  channel: string;
  status: string;
  retry_count: number;
  provider_message_id: string | null;
  error_details: string | null;
  created_at: string;
  sent_at: string | null;
};

const columns: AdminColumn<AdminEmailDelivery>[] = [
  {
    label: "Event",
    render: (delivery) => (
      <div>
        <p className="font-medium">{delivery.title}</p>
        <p className="mt-1 text-xs text-muted-foreground">{delivery.event_type}</p>
      </div>
    ),
  },
  { label: "Channel", render: (delivery) => delivery.channel },
  {
    label: "Delivery",
    render: (delivery) => <Badge variant="secondary">{delivery.status === "accepted" ? "Accepted by provider" : delivery.status.replaceAll("_", " ")}</Badge>,
  },
  { label: "Retries", render: (delivery) => delivery.retry_count },
  {
    label: "Failure detail",
    render: (delivery) => (
      <span className="font-mono text-xs text-muted-foreground">
        {delivery.error_details ?? "—"}
      </span>
    ),
  },
  {
    label: "Logged",
    render: (delivery) => new Date(delivery.created_at).toLocaleString("en-IN"),
  },
];

export default function AdminNotificationsPage() {
  return (
    <AdminResourceTable<AdminEmailDelivery>
      columns={columns}
      description="Email attempts, provider acceptance, and sanitized failure codes. Inbox delivery confirmation is unavailable."
      emptyMessage="No delivery records match this search."
      endpoint="/api/admin/email-deliveries"
      statusOptions={[
        "pending",
        "sending",
        "accepted",
        "retrying",
        "failed",
        "disabled",
        "suppressed",
      ]}
      title="Notification monitoring"
    />
  );
}
