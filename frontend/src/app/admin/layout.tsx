import type { ReactNode } from "react";

import { AdminNavigationProvider } from "@/components/admin-shell";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return <AdminNavigationProvider>{children}</AdminNavigationProvider>;
}
