import { Suspense } from "react";
import { SupportWorkspace } from "@/components/support-workspace";

export default function CustomerSupportPage() {
  return <Suspense fallback={<p className="page-container py-16" role="status">Loading support…</p>}><SupportWorkspace mode="customer" /></Suspense>;
}
