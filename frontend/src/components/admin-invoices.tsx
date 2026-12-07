"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Download, RotateCw } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { AdminResourceTable } from "@/components/admin-resource-table";
import type { AdminColumn } from "@/components/admin-resource-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { formatPrice } from "@/lib/format";

type AdminInvoice = {
  id: string;
  order_id: string;
  user_id: string;
  invoice_number: string;
  order_number: string;
  customer_name: string;
  amount: string;
  currency: "INR";
  status: "pending" | "generated" | "failed";
  created_at: string;
};

function InvoiceActions({ invoice }: { invoice: AdminInvoice }) {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);

  async function retry() {
    setBusy(true);
    try {
      await apiFetch(`/api/admin/invoices/${invoice.id}/retry`, { method: "POST" });
      await client.invalidateQueries({ queryKey: ["admin-resource", "/api/admin/invoices"] });
      toast.success("Invoice generated.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Invoice retry failed.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="flex gap-2">
    {invoice.status === "generated" && <Button nativeButton={false} render={<a href={`/api/admin/invoices/${invoice.id}/download`} download={`${invoice.invoice_number}.pdf`} />} size="sm" variant="outline"><Download /> PDF</Button>}
    {invoice.status === "failed" && <Button disabled={busy} onClick={() => void retry()} size="sm" variant="outline"><RotateCw className={busy ? "animate-spin" : ""} /> Retry</Button>}
  </div>;
}

const columns: AdminColumn<AdminInvoice>[] = [
  { label: "Invoice", render: (invoice) => <div><p className="font-medium">{invoice.invoice_number || "Pending number"}</p><p className="text-xs text-muted-foreground">Order {invoice.order_number}</p></div> },
  { label: "Customer", render: (invoice) => invoice.customer_name || "Customer" },
  { label: "Date", render: (invoice) => new Date(invoice.created_at).toLocaleDateString("en-IN") },
  { label: "Amount", render: (invoice) => formatPrice(invoice.amount) },
  { label: "Status", render: (invoice) => <Badge variant={invoice.status === "generated" ? "secondary" : "outline"}>{invoice.status}</Badge> },
  { label: "Actions", render: (invoice) => <InvoiceActions invoice={invoice} /> },
];

export function AdminInvoices() {
  return <div className="space-y-12">
    <AdminResourceTable<AdminInvoice> columns={columns} description="Private order invoices generated from confirmed payments. Original invoices remain unchanged when refunds are issued." emptyMessage="No invoices match this search." endpoint="/api/admin/invoices" statusOptions={["pending", "generating", "generated", "failed"]} title="Invoices" />
    <AdminCreditNotes />
  </div>;
}

type AdminCreditNote = { id: string; credit_note_number: string; invoice_number: string; order_number: string; refund_reference: string; amount: string; status: string; created_at: string };

function AdminCreditNotes() {
  const creditColumns: AdminColumn<AdminCreditNote>[] = [
    { label: "Credit note", render: (note) => <div><p className="font-medium">{note.credit_note_number}</p><p className="text-xs text-muted-foreground">Invoice {note.invoice_number}</p></div> },
    { label: "Order", render: (note) => note.order_number },
    { label: "Refund reference", render: (note) => <span className="font-mono text-xs">{note.refund_reference}</span> },
    { label: "Amount", render: (note) => formatPrice(note.amount) },
    { label: "Status", render: (note) => <Badge variant={note.status === "generated" ? "secondary" : "outline"}>{note.status}</Badge> },
    { label: "PDF", render: (note) => note.status === "generated" ? <Button nativeButton={false} render={<a href={`/api/admin/credit-notes/${note.id}/download`} download={`${note.credit_note_number}.pdf`} />} size="sm" variant="outline"><Download /> PDF</Button> : "Preparing" },
  ];
  return <AdminResourceTable<AdminCreditNote> columns={creditColumns} description="Provider-confirmed refund documents linked to their original invoice." emptyMessage="No refund credit notes yet." endpoint="/api/admin/credit-notes" statusOptions={["pending", "generated", "failed"]} title="Refund credit notes" />;
}
