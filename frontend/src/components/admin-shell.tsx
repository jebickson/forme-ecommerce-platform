"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  ArrowLeft,
  LogOut,
  Boxes,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  DatabaseBackup,
  FileText,
  LayoutDashboard,
  LifeBuoy,
  ShieldCheck,
  MailCheck,
  Menu,
  Package,
  PackageCheck,
  RotateCcw,
  SearchCheck,
  Sparkles,
  Tags,
  Truck,
  Users,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useState } from "react";
import type { ReactNode } from "react";

import { toast } from "sonner";

import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import type { User } from "@/lib/types";

const navigation = [
  { href: "/admin", label: "Overview", icon: LayoutDashboard },
  { href: "/admin/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/admin/recommendations", label: "Recommendations", icon: Sparkles },
  { href: "/admin/search", label: "Search analytics", icon: SearchCheck },
  { href: "/admin/orders", label: "Orders", icon: Package },
  { href: "/admin/products", label: "Products & inventory", icon: Boxes },
  { href: "/admin/inventory", label: "Stock management", icon: PackageCheck },
  { href: "/admin/reviews", label: "Reviews & ratings", icon: MailCheck },
  { href: "/admin/categories", label: "Categories", icon: Tags },
  { href: "/admin/coupons", label: "Coupons & Offers", icon: Tags },
  { href: "/admin/shipments", label: "Shipments", icon: Truck },
  { href: "/admin/payments", label: "Payments", icon: CreditCard },
  { href: "/admin/invoices", label: "Invoices", icon: FileText },
  { href: "/admin/after-sales", label: "Returns and refunds", icon: RotateCcw },
  { href: "/admin/customers", label: "Customers", icon: Users },
  { href: "/admin/notifications", label: "Notifications", icon: MailCheck },
  { href: "/admin/support", label: "Customer Support", icon: LifeBuoy },
  { href: "/admin/health", label: "System health", icon: Activity },
  { href: "/admin/backup", label: "Backup and recovery", icon: DatabaseBackup },
  { href: "/admin/security", label: "Security", icon: ShieldCheck },
];

const AdminNavigationContext = createContext({
  collapsed: false,
  toggle: () => {},
});

export function AdminNavigationProvider({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <AdminNavigationContext.Provider value={{ collapsed, toggle: () => setCollapsed((value) => !value) }}>
      {children}
    </AdminNavigationContext.Provider>
  );
}

export function AdminShell({
  admin,
  children,
  supportAgentOnly = false,
}: {
  admin: Pick<User, "first_name" | "last_name" | "email">;
  children: ReactNode;
  supportAgentOnly?: boolean;
}) {
  const pathname = usePathname();
  const { collapsed, toggle } = useContext(AdminNavigationContext);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const queryClient = useQueryClient();

  async function signOut() {
    setSigningOut(true);
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
      queryClient.clear();
      window.location.replace("/admin/login");
    } catch {
      setSigningOut(false);
      toast.error("Unable to sign out. Please try again.");
    }
  }

  return (
    <div className="page-container py-5 sm:py-8">
      <div className="mb-5 flex items-center justify-between gap-3">
        <Button
          className="rounded-full"
          nativeButton={false}
          render={<Link href="/" />}
          variant="outline"
        >
          <ArrowLeft aria-hidden="true" className="size-4" />
          Return to storefront
        </Button>
        <Button
          aria-label={mobileOpen ? "Close admin navigation" : "Open admin navigation"}
          className="size-10 rounded-full lg:hidden"
          onClick={() => setMobileOpen((open) => !open)}
          size="icon"
          variant="outline"
        >
          {mobileOpen ? <X /> : <Menu />}
        </Button>
      </div>
      <div className="grid min-h-[calc(100vh-12rem)] gap-5 lg:grid-cols-[auto_minmax(0,1fr)]">
        <aside
          className={`${
            mobileOpen ? "block" : "hidden"
          } rounded-[24px] border border-border bg-card p-3 lg:block ${
            collapsed ? "lg:w-[76px]" : "lg:w-[250px]"
          }`}
        >
          <div className="mb-5 hidden items-center justify-between px-2 pt-2 lg:flex">
            {!collapsed && <span className="eyebrow">Workspace</span>}
            <Button
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="size-8 rounded-full"
              onClick={toggle}
              size="icon"
              variant="ghost"
            >
              {collapsed ? <ChevronRight /> : <ChevronLeft />}
            </Button>
          </div>
          <nav aria-label="Admin navigation" className="grid gap-1">
            {navigation.filter(({ href }) => !supportAgentOnly || href === "/admin/support").map(({ href, label, icon: Icon }) => {
              const active =
                pathname === href ||
                (href !== "/admin" && pathname.startsWith(`${href}/`));
              return (
                <Link
                  aria-current={active ? "page" : undefined}
                  className={`flex min-h-11 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors ${
                    active
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  }`}
                  href={href}
                  key={href}
                  onClick={() => setMobileOpen(false)}
                  title={collapsed ? label : undefined}
                >
                  <Icon aria-hidden="true" className="size-[18px] shrink-0" />
                  <span className={collapsed ? "lg:hidden" : ""}>{label}</span>
                </Link>
              );
            })}
          </nav>
          <div className="mt-6 border-t border-border px-3 pt-4">
            {!collapsed && (
              <>
                <p className="truncate text-sm font-medium">
                  {admin.first_name} {admin.last_name}
                </p>
                <p className="mt-1 truncate text-xs text-muted-foreground">
                  {admin.email}
                </p>
              </>
            )}
            <Button
              aria-label="Sign out"
              className="mt-3 w-full rounded-xl"
              disabled={signingOut}
              onClick={signOut}
              type="button"
              variant="outline"
            >
              <LogOut aria-hidden="true" className="size-4" />
              <span className={collapsed ? "lg:hidden" : ""}>
                {signingOut ? "Signing out..." : "Sign out"}
              </span>
            </Button>
          </div>
        </aside>
        <section className="min-w-0 rounded-[24px] border border-border bg-card p-4 sm:p-6 lg:p-8">
          {children}
        </section>
      </div>
    </div>
  );
}
