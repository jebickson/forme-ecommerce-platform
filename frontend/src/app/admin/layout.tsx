import type { ReactNode } from "react";

import { AdminNavigationProvider } from "@/components/admin-shell";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return <AdminNavigationProvider><div data-admin-workspace>{children}</div></AdminNavigationProvider>;
}
