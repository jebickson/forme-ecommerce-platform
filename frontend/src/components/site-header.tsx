"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bell, Menu, Search, ShoppingBag, UserRound, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import { ApiError, getNotifications, useCurrentUserQueryOptions } from "@/lib/api";
import { useCart } from "@/lib/use-cart";

const navigation = [
  { label: "Shop all", href: "/products" },
  { label: "Categories", href: "/categories" },
  { label: "Our story", href: "/#story" },
];

export function SiteHeader() {
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const { data: user } = useQuery({
    ...useCurrentUserQueryOptions(),
    retry: (count, error) =>
      count < 1 && !(error instanceof ApiError && error.status === 401),
  });
  const { itemCount } = useCart();
  const { data: notifications } = useQuery({
    queryKey: ["notifications", user?.id],
    queryFn: () => getNotifications(1),
    enabled: Boolean(user),
    staleTime: 30_000,
    retry: false,
  });

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = search.trim();
    router.push(value ? `/products?q=${encodeURIComponent(value)}` : "/products");
    setMenuOpen(false);
  }

  return (
    <header className="sticky top-0 z-40 border-b border-border/70 bg-background/95 backdrop-blur-xl">
      <div className="hidden bg-primary px-4 py-2 text-center text-[11px] font-medium tracking-[0.16em] text-primary-foreground sm:block">
        THOUGHTFUL OBJECTS, MADE TO LAST
        <span className="mx-2 opacity-50">·</span>
        EXPLORE THE COLLECTION
      </div>
      <div className="page-container">
        <div className="flex h-[76px] items-center justify-between gap-5">
          <Button
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            className="size-10 shrink-0 rounded-full lg:hidden"
            onClick={() => setMenuOpen((open) => !open)}
            size="icon"
            variant="ghost"
          >
            {menuOpen ? <X /> : <Menu />}
          </Button>

          <Link
            aria-label="Forme home"
            className="font-heading text-[25px] font-semibold tracking-[-0.08em] sm:text-[28px]"
            href="/"
          >
            forme<span className="text-primary">.</span>
          </Link>

          <nav aria-label="Main navigation" className="hidden items-center gap-8 lg:flex">
            {navigation.map((item) => (
              <Link
                className="text-[13px] font-medium text-muted-foreground transition-colors hover:text-foreground"
                href={item.href}
                key={item.href}
              >
                {item.label}
              </Link>
            ))}
          </nav>

          <form
            className="relative hidden w-full max-w-[330px] md:block"
            onSubmit={submitSearch}
            role="search"
          >
            <Search
              aria-hidden="true"
              className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <input
              aria-label="Search products"
              className="h-10 w-full rounded-full border border-border bg-muted/50 pl-10 pr-4 text-sm outline-none transition focus:border-primary/40 focus:bg-background focus:ring-4 focus:ring-primary/10"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search the collection"
              value={search}
            />
          </form>

          <div className="flex shrink-0 items-center gap-1">
            <Button
              aria-label="Search products"
              className="size-10 rounded-full md:hidden"
              onClick={() => router.push("/products")}
              size="icon"
              variant="ghost"
            >
              <Search />
            </Button>
            <ThemeToggle />
            {user && (
              <Link
                aria-label={`Notifications, ${notifications?.unread_count ?? 0} unread`}
                className="relative inline-flex size-10 items-center justify-center rounded-full transition hover:bg-muted"
                href="/notifications"
              >
                <Bell aria-hidden="true" className="size-[19px]" />
                {(notifications?.unread_count ?? 0) > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 flex size-[18px] items-center justify-center rounded-full bg-primary text-[10px] font-semibold text-primary-foreground">
                    {(notifications?.unread_count ?? 0) > 99
                      ? "99+"
                      : notifications?.unread_count}
                  </span>
                )}
              </Link>
            )}
            <Link
              aria-label={user ? "Your account" : "Sign in"}
              className="inline-flex size-10 items-center justify-center rounded-full transition hover:bg-muted"
              href={user ? "/account" : "/login"}
            >
              <UserRound aria-hidden="true" className="size-[19px]" />
            </Link>
            <Link
              aria-label={`Shopping bag, ${itemCount} items`}
              className="relative inline-flex size-10 items-center justify-center rounded-full transition hover:bg-muted"
              href="/cart"
            >
              <ShoppingBag aria-hidden="true" className="size-[19px]" />
              {itemCount > 0 && (
                <span className="absolute -right-0.5 -top-0.5 flex size-[18px] items-center justify-center rounded-full bg-primary text-[10px] font-semibold text-primary-foreground">
                  {itemCount > 99 ? "99+" : itemCount}
                </span>
              )}
            </Link>
          </div>
        </div>

        {menuOpen && (
          <div className="border-t border-border py-5 lg:hidden">
            <form className="relative mb-5 md:hidden" onSubmit={submitSearch}>
              <Search className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <input
                aria-label="Search products"
                className="h-11 w-full rounded-full border border-border bg-muted/50 pl-10 pr-4 text-sm outline-none focus:border-primary/40"
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search the collection"
                value={search}
              />
            </form>
            <nav aria-label="Mobile navigation" className="grid gap-1">
              {navigation.map((item) => (
                <Link
                  className="flex items-center justify-between rounded-xl px-3 py-3 text-sm font-medium hover:bg-muted"
                  href={item.href}
                  key={item.href}
                  onClick={() => setMenuOpen(false)}
                >
                  {item.label}
                  <ArrowRight className="size-4 text-muted-foreground" />
                </Link>
              ))}
            </nav>
          </div>
        )}
      </div>
    </header>
  );
}
