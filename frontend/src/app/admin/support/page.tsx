import { Suspense } from "react";
import { SupportAgentPage } from "@/components/support-access";
import { SupportWorkspace } from "@/components/support-workspace";

export default function AdminSupportPage() {
  return (
    <Suspense fallback={<p className="page-container py-16 text-sm text-muted-foreground" role="status">Checking support access…</p>}>
      <SupportAgentPage><SupportWorkspace mode="admin" /></SupportAgentPage>
    </Suspense>
  );
}
