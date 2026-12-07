"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/lib/api";
import { AdminResourceTable } from "@/components/admin-resource-table";
import type { AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";
import type { User } from "@/lib/types";

function CustomerDetails({ id }: { id: string }) {
  const details = useQuery({
    queryKey: ["admin-customer", id],
    queryFn: () => apiFetch<User>(`/api/admin/customers/${id}`),
  });

  if (details.isPending) return <p role="status">Loading customer details...</p>;
  if (details.isError) return <p role="status">Customer details are unavailable.</p>;

  return (
    <dl className="mt-2 space-y-1 text-xs">
      <dt>Customer ID</dt>
      <dd className="font-mono">{details.data.id}</dd>
      <dt>Last profile update</dt>
      <dd>{new Date(details.data.updated_at).toLocaleString("en-IN")}</dd>
    </dl>
  );
}

function CustomerDisclosure({ id }: { id: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer">View details</summary>
      {open && <CustomerDetails id={id} />}
    </details>
  );
}

const columns: AdminColumn<User>[] = [
  {
    label: "Customer",
    render: (user) => (
      <div>
        <p className="font-medium">
          {user.first_name} {user.last_name}
        </p>
        <p className="mt-1 text-xs text-muted-foreground">{user.email}</p>
      </div>
    ),
  },
  {
    label: "Account",
    render: (user) => (
      <div className="flex flex-wrap gap-2">
        <Badge variant={user.is_active ? "secondary" : "outline"}>
          {user.is_active ? "Active" : "Inactive"}
        </Badge>
        <Badge variant="outline">{user.is_verified ? "Verified" : "Unverified"}</Badge>
      </div>
    ),
  },
  {
    label: "Joined",
    render: (user) => new Date(user.created_at).toLocaleDateString("en-IN"),
  },
  {
    label: "Details",
    render: (user) => <CustomerDisclosure id={user.id} />,
  },
];

export default function AdminCustomersPage() {
  return (
    <AdminResourceTable<User>
      columns={columns}
      description="Registered customer accounts and verification state. Passwords and authentication credentials are never included."
      emptyMessage="No customers match this search."
      endpoint="/api/admin/customers"
      title="Customers"
    />
  );
}
