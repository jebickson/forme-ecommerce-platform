"use client";

import { Menu as AccountMenu } from "@base-ui/react/menu";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bell, Menu, Search, ShieldCheck, ShoppingBag, UserRound, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Image from "next/image";

import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import { ApiError, apiFetch, getNotifications, getSearchSuggestions, useCurrentUserQueryOptions } from "@/lib/api";
import { WishlistNavigation } from "@/components/wishlist-controls";
import { useCart } from "@/lib/use-cart";
import { formatPrice } from "@/lib/format";
import { useIsClient } from "@/lib/use-is-client";

type AdminSession =
  | { access: "admin"; user: { id: string } }
  | { access: "anonymous" | "forbidden" };

const accountMenuItem = "flex min-h-10 items-center gap-2 rounded-lg px-3 text-sm outline-none data-highlighted:bg-muted";

const navigation = [
  { label: "Shop all", href: "/products" },
  { label: "Categories", href: "/categories" },
  { label: "Our story", href: "/about" },
];

export function SiteHeader() {
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const { data: user, isSuccess: hasUser } = useQuery({
    ...useCurrentUserQueryOptions(),
    retry: (count, error) =>
      count < 1 && !(error instanceof ApiError && error.status === 401),
  });
  const adminSession = useQuery({
    queryKey: ["admin-navigation-session", user?.id],
    queryFn: ({ signal }) => apiFetch<AdminSession>("/api/admin/session", { cache: "no-store", signal }),
    enabled: hasUser && Boolean(user?.id),
    retry: false,
  });
  const showAdminNavigation =
    hasUser && !adminSession.isFetching && adminSession.isSuccess &&
    adminSession.data.access === "admin" && adminSession.data.user.id === user?.id;
  const { itemCount } = useCart();
  const { data: notifications } = useQuery({
    queryKey: ["notifications", user?.id, "bell"],
    queryFn: () => getNotifications(1),
    enabled: Boolean(user),
    refetchInterval: 10_000,
    retry: false,
  });

  return (
    <header className="sticky top-0 z-40 border-b border-border/70 bg-background/95 backdrop-blur-xl">
      <div className="hidden bg-primary px-4 py-2 text-center text-[11px] font-medium tracking-[0.16em] text-primary-foreground sm:block">
        THOUGHTFUL OBJECTS, MADE TO LAST
        <span className="mx-2 opacity-50">·</span>
        EXPLORE THE COLLECTION
      </div>
      <div className="page-container max-[379px]:w-[calc(100%_-_1rem)]">
        <div className="flex h-[76px] items-center justify-between gap-1.5 sm:gap-5">
          <Button
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            className="size-8 shrink-0 rounded-full sm:size-10 lg:hidden"
            onClick={() => setMenuOpen((open) => !open)}
            size="icon"
            variant="ghost"
          >
            {menuOpen ? <X /> : <Menu />}
          </Button>

          <Link
            aria-label="JebicksonShop home"
            className="font-heading text-[18px] font-semibold tracking-[-0.08em] sm:text-[26px]"
            href="/"
          >
            jebicksonshop<span className="text-primary">.</span>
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

          <HeaderSearch className="hidden w-full max-w-[330px] md:block" />

          <div className="flex shrink-0 items-center sm:gap-1 max-sm:[&>button]:size-8">
            <Button
              aria-label="Search products"
              className="size-10 rounded-full max-[359px]:hidden md:hidden"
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
                className="relative inline-flex size-8 items-center justify-center rounded-full transition hover:bg-muted sm:size-10"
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
            {showAdminNavigation && (
              <Button
                aria-label="Admin Dashboard"
                className="size-8 rounded-full text-primary sm:size-10 xl:w-auto xl:gap-2 xl:px-3"
                nativeButton={false}
                render={<Link href="/admin" />}
                size="icon"
                variant="outline"
              >
                <ShieldCheck aria-hidden="true" className="size-[19px]" />
                <span className="hidden xl:inline">Admin Dashboard</span>
              </Button>
            )}
            {user ? (
              <AccountMenu.Root modal={false}>
                <AccountMenu.Trigger
                  aria-label="Your account"
                  render={<Button className="size-8 rounded-full sm:size-10" size="icon" variant="ghost" />}
                >
                  <UserRound aria-hidden="true" className="size-[19px]" />
                </AccountMenu.Trigger>
                <AccountMenu.Portal>
                  <AccountMenu.Positioner align="end" className="z-50" sideOffset={8}>
                    <AccountMenu.Popup className="min-w-48 rounded-2xl border border-border bg-card p-1.5 text-card-foreground shadow-lg">
                      <AccountMenu.LinkItem className={accountMenuItem} closeOnClick render={<Link href="/account" />}>
                        <UserRound aria-hidden="true" className="size-4" />
                        Your account
                      </AccountMenu.LinkItem>
                      <AccountMenu.LinkItem className={accountMenuItem} closeOnClick render={<Link href="/wishlist" />}>
                        Wishlist
                      </AccountMenu.LinkItem>
                      {showAdminNavigation && <AccountMenu.LinkItem className={accountMenuItem} closeOnClick render={<Link href="/admin" />}>
                        <ShieldCheck aria-hidden="true" className="size-4 text-primary" />
                        Admin Dashboard
                      </AccountMenu.LinkItem>}
                    </AccountMenu.Popup>
                  </AccountMenu.Positioner>
                </AccountMenu.Portal>
              </AccountMenu.Root>
            ) : (
              <Link
                aria-label={user ? "Your account" : "Sign in"}
                className="inline-flex size-8 items-center justify-center rounded-full transition hover:bg-muted sm:size-10"
                href={user ? "/account" : "/login"}
              >
                <UserRound aria-hidden="true" className="size-[19px]" />
              </Link>
            )}
            <WishlistNavigation />
            <Link
              aria-label={`Shopping bag, ${itemCount} items`}
              className="relative inline-flex size-8 items-center justify-center rounded-full transition hover:bg-muted sm:size-10"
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
            <HeaderSearch className="relative mb-5 md:hidden" onNavigate={() => setMenuOpen(false)} />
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

function HeaderSearch({ className, onNavigate }: { className?: string; onNavigate?: () => void }) {
  const router = useRouter();
  const isClient = useIsClient();
  const [value, setValue] = useState("");
  const [debounced, setDebounced] = useState("");
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(-1);
  const [recent, setRecent] = useState<string[]>([]);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const stored = window.localStorage.getItem("jebicksonshop:recent-searches");
      if (!stored) return;
      try {
        const parsed: unknown = JSON.parse(stored);
        if (Array.isArray(parsed)) setRecent(parsed.filter((item): item is string => typeof item === "string").slice(0, 8));
      } catch { window.localStorage.removeItem("jebicksonshop:recent-searches"); }
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [value]);
  const suggestions = useQuery({
    queryKey: ["search-suggestions", debounced],
    queryFn: ({ signal }) => getSearchSuggestions(debounced, signal),
    enabled: isClient && debounced.length >= 2 && focused,
    staleTime: 30_000,
  });
  const products = suggestions.data?.products ?? [];
  const trending = suggestions.data?.trending ?? [];
  const options = products.map((item) => ({ id: item.id, label: item.name, href: `/products/${item.id}`, product: item }));
  const listId = "header-search-options";

  function saveSearch(search: string) {
    const next = [search, ...recent.filter((item) => item.toLocaleLowerCase() !== search.toLocaleLowerCase())].slice(0, 8);
    setRecent(next);
    window.localStorage.setItem("jebicksonshop:recent-searches", JSON.stringify(next));
  }
  function submit(search = value) {
    const query = search.trim();
    if (!query) return;
    saveSearch(query);
    setFocused(false);
    router.push(`/products?q=${encodeURIComponent(query)}`);
    onNavigate?.();
  }
  function selectProduct(product: (typeof products)[number]) {
    if (debounced) void apiFetch("/api/search/click", { method: "POST", body: JSON.stringify({ query: debounced, product_id: product.id }) }).catch(() => undefined);
    router.push(`/products/${product.id}`);
    setFocused(false);
    onNavigate?.();
  }

  return (
    <div className={`relative ${className ?? ""}`}>
      <form onSubmit={(event) => { event.preventDefault(); submit(); }} role="search">
        <Search aria-hidden="true" className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <input
          aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
          aria-autocomplete="list"
          aria-controls={listId}
          aria-expanded={focused && (debounced.length > 0 || recent.length > 0)}
          role="combobox"
          aria-label="Search products"
          className={`w-full rounded-full border border-border bg-muted/50 pl-10 pr-4 text-sm outline-none transition focus:border-primary/40 focus:bg-background focus:ring-4 focus:ring-primary/10 ${onNavigate ? "h-11" : "h-10"}`}
          onBlur={() => window.setTimeout(() => setFocused(false), 140)}
          onChange={(event) => { setValue(event.target.value); setActive(-1); }}
          onFocus={() => setFocused(true)}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" && options.length) { event.preventDefault(); setActive((index) => (index + 1) % options.length); }
            if (event.key === "ArrowUp" && options.length) { event.preventDefault(); setActive((index) => index <= 0 ? options.length - 1 : index - 1); }
            if (event.key === "Escape") setFocused(false);
            if (event.key === "Enter" && active >= 0 && products[active]) { event.preventDefault(); selectProduct(products[active]); }
          }}
          placeholder="Search the collection"
          value={value}
        />
      </form>
      {focused && (value.trim().length > 0 || recent.length > 0) && (
        <div className="absolute left-0 right-0 top-[calc(100%+8px)] z-50 max-h-[min(70vh,480px)] overflow-y-auto rounded-2xl border border-border bg-card p-2 text-card-foreground shadow-xl" id={listId} role="listbox">
          {suggestions.isFetching && <p className="px-3 py-2 text-xs text-muted-foreground">Searching…</p>}
          {suggestions.isError && <p className="px-3 py-2 text-xs text-muted-foreground">Suggestions unavailable. Press Enter to search.</p>}
          {products.map((product, index) => (
            <button aria-selected={active === index} className="flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-muted" id={`${listId}-${index}`} key={product.id} onMouseDown={(event) => event.preventDefault()} onClick={() => selectProduct(product)} role="option" type="button">
              <span className="relative size-11 shrink-0 overflow-hidden rounded-lg bg-muted">{product.image_url ? <Image alt="" className="object-cover" fill sizes="44px" src={product.image_url} unoptimized /> : null}</span>
              <span className="min-w-0 flex-1 truncate text-sm">{product.name}</span><span className="text-xs text-muted-foreground">{formatPrice(product.price)}</span>
            </button>
          ))}
          {trending.length > 0 && <div className="border-t border-border px-2 pb-1 pt-3"><p className="eyebrow mb-2">Trending searches</p><div className="flex flex-wrap gap-1.5">{trending.map((item) => <button className="rounded-full bg-muted px-2.5 py-1 text-xs hover:text-primary" key={item.query} onMouseDown={(event) => event.preventDefault()} onClick={() => { setValue(item.query); submit(item.query); }} type="button">{item.query}</button>)}</div></div>}
          {!value.trim() && recent.length > 0 && <div className="border-t border-border px-2 pb-1 pt-3"><div className="mb-2 flex items-center justify-between"><p className="eyebrow">Recent searches</p><button className="text-[11px] text-muted-foreground underline" onMouseDown={(event) => event.preventDefault()} onClick={() => { setRecent([]); window.localStorage.removeItem("jebicksonshop:recent-searches"); }} type="button">Clear</button></div><div className="flex flex-wrap gap-1.5">{recent.map((item) => <button className="rounded-full bg-muted px-2.5 py-1 text-xs hover:text-primary" key={item} onMouseDown={(event) => event.preventDefault()} onClick={() => { setValue(item); submit(item); }} type="button">{item}</button>)}</div></div>}
          {debounced.length >= 2 && products.length === 0 && !suggestions.isFetching && <button className="w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-muted" onMouseDown={(event) => event.preventDefault()} onClick={() => submit()}>Search for “{debounced}”</button>}
        </div>
      )}
    </div>
  );
}
