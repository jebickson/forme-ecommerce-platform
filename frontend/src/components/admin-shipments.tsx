"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { AdminResourceTable } from "@/components/admin-resource-table";
import type { AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import type { Shipment, ShipmentStatus } from "@/lib/types";

const nextStatuses: Record<ShipmentStatus, ShipmentStatus[]> = {
  Processing: ["Packed", "Cancelled"],
  Packed: ["Shipped", "Cancelled"],
  Shipped: ["Out for Delivery"],
  "Out for Delivery": ["Delivered"],
  Delivered: [],
  Cancelled: [],
};

function ShipmentStatusAction({ shipment }: { shipment: Shipment }) {
  const queryClient = useQueryClient();
  const [nextStatus, setNextStatus] = useState<ShipmentStatus | "">("");
  const update = useMutation({
    mutationFn: () =>
      apiFetch<Shipment>(`/api/admin/shipments/${shipment.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      }),
    onSuccess: async () => {
      toast.success(`Shipment updated to ${nextStatus}.`);
      setNextStatus("");
      await queryClient.invalidateQueries({ queryKey: ["admin-resource", "/api/admin/shipments"] });
      await queryClient.invalidateQueries({ queryKey: ["shipment"] });
    },
    onError: (error) =>
      toast.error(error instanceof Error ? error.message : "Shipment update failed."),
  });
  const options = nextStatuses[shipment.status];

  if (options.length === 0) return <span className="text-xs text-muted-foreground">No further update</span>;
  return (
    <div className="flex items-center gap-2">
      <select
        aria-label={`Next status for ${shipment.order_number}`}
        className="h-9 max-w-40 rounded-full border border-border bg-background px-3 text-xs"
        onChange={(event) => setNextStatus(event.target.value as ShipmentStatus | "")}
        value={nextStatus}
      >
        <option value="">Update status</option>
        {options.map((status) => (
          <option key={status} value={status}>{status}</option>
        ))}
      </select>
      <Button
        className="h-9 rounded-full"
        disabled={!nextStatus || update.isPending}
        onClick={() => {
          if (window.confirm(`Change ${shipment.order_number} to ${nextStatus}?`)) {
            update.mutate();
          }
        }}
        size="sm"
        variant="outline"
      >
        {update.isPending ? <LoaderCircle className="size-4 animate-spin" /> : "Apply"}
      </Button>
    </div>
  );
}

const shipmentColumns: AdminColumn<Shipment>[] = [
  {
    label: "Shipment",
    render: (shipment) => (
      <div>
        <p className="font-medium">{shipment.order_number}</p>
        <p className="mt-1 font-mono text-xs text-muted-foreground">{shipment.tracking_number}</p>
      </div>
    ),
  },
  {
    label: "Destination",
    render: (shipment) => (
      <div>
        <p>{shipment.shipping_address.city}, {shipment.shipping_address.state}</p>
        <p className="mt-1 text-xs text-muted-foreground">
          {shipment.shipping_address.recipient_name}
        </p>
      </div>
    ),
  },
  {
    label: "Status",
    render: (shipment) => <Badge variant="secondary">{shipment.status}</Badge>,
  },
  {
    label: "Estimated delivery",
    render: (shipment) => new Date(shipment.estimated_delivery_at).toLocaleDateString("en-IN"),
  },
  {
    label: "Status update",
    render: (shipment) => <ShipmentStatusAction shipment={shipment} />,
  },
];

export function AdminShipments() {
  return (
    <AdminResourceTable<Shipment>
      columns={shipmentColumns}
      description="Track paid shipments and advance them through the delivery service's validated status transitions. Updates continue publishing the existing notification events."
      emptyMessage="No shipments match this search."
      endpoint="/api/admin/shipments"
      statusOptions={[
        "Processing",
        "Packed",
        "Shipped",
        "Out for Delivery",
        "Delivered",
        "Cancelled",
      ]}
      title="Shipments"
    />
  );
}
