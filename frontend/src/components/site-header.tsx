"use client";

import { Menu as AccountMenu } from "@base-ui/react/menu";
import { useQuery } from "@tanstack/react-query";
import { Bell, ChevronDown, Grid2X2, Heart, House, Package, Search, ShieldCheck, ShoppingCart, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Image from "next/image";

import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import { ApiError, apiFetch, getNotifications, getSearchSuggestions, useCurrentUserQueryOptions } from "@/lib/api";
import { WishlistNavigation } from "@/components/wishlist-controls";
import { useCart } from "@/lib/use-cart";
import { formatPrice } from "@/lib/format";
import { productImageSrc } from "@/lib/product-image";
import { useIsClient } from "@/lib/use-is-client";

type AdminSession =
  | { access: "admin"; user: { id: string } }
  | { access: "anonymous" | "forbidden" };

const accountMenuItem = "flex min-h-10 items-center gap-2 rounded-lg px-3 text-sm outline-none data-highlighted:bg-muted";

export function SiteHeader() {
  const pathname = usePathname();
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
    <>
    <header className="market-header sticky top-0 z-40 border-b border-border bg-card shadow-sm">
      <div className="page-container market-header-content">
          <Link
            aria-label="JebicksonShop home"
            className="market-logo whitespace-nowrap text-[21px] font-bold tracking-[-0.08em] text-primary sm:text-[27px]"
            href="/"
          >
            jebicksonshop<span className="market-logo-dot">.</span>
          </Link>

          <HeaderSearch className="market-header-search" />

          <div className="market-header-actions flex shrink-0 items-center justify-end gap-0.5 sm:gap-1">
            <ThemeToggle />
            {user && (
              <Link
                aria-label={`Notifications, ${notifications?.unread_count ?? 0} unread`}
                className="market-nav-icon"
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
                className="size-9 rounded-md text-primary xl:w-auto xl:gap-2 xl:px-3"
                nativeButton={false}
                render={<Link href="/admin" />}
                size="icon"
                variant="outline"
              >
                <ShieldCheck aria-hidden="true" className="size-[19px]" />
                <span className="hidden xl:inline">Admin Dashboard</span>
              </Button>
            )}
            <Link aria-label="My Orders" className="market-nav-icon hidden! md:inline-flex!" href={user ? "/orders" : "/login?next=%2Forders"}>
              <Package aria-hidden="true" className="size-[19px]" /><span className="hidden lg:inline">My Orders</span>
            </Link>
            {user ? (
              <AccountMenu.Root modal={false}>
                <AccountMenu.Trigger
                  aria-label="Your account"
                  render={<Button className="h-10 min-w-9 gap-1.5 rounded-md px-2" variant="ghost" />}
                >
                  <UserRound aria-hidden="true" className="size-[19px]" />
                  <span className="hidden lg:inline">Account</span><ChevronDown aria-hidden="true" className="hidden size-3 md:inline" />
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
                      <AccountMenu.LinkItem className={accountMenuItem} closeOnClick render={<Link href="/orders" />}>
                        My Orders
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
                aria-label="Sign in"
                className="market-nav-icon market-sign-in"
                href="/login"
              >
                <UserRound aria-hidden="true" className="size-[19px]" />
                <span className="hidden lg:inline">Login</span>
              </Link>
            )}
            <div className="hidden md:block"><WishlistNavigation /></div>
            <Link
              aria-label={`Shopping bag, ${itemCount} items`}
              className="market-nav-icon"
              href="/cart"
            >
              <ShoppingCart aria-hidden="true" className="size-[19px]" /><span className="hidden lg:inline">Cart</span>
              {itemCount > 0 && (
                <span className="absolute -right-0.5 -top-0.5 flex size-[18px] items-center justify-center rounded-full bg-primary text-[10px] font-semibold text-primary-foreground">
                  {itemCount > 99 ? "99+" : itemCount}
                </span>
              )}
            </Link>
          </div>
      </div>
    </header>
    {!pathname.startsWith("/admin") && <nav aria-label="Mobile shopping navigation" className="market-bottom-nav">
      {[
        { href: "/", label: "Home", icon: House },
        { href: "/categories", label: "Categories", icon: Grid2X2 },
        { href: "/wishlist", label: "Wishlist", icon: Heart },
        { href: "/cart", label: "Cart", icon: ShoppingCart },
        { href: user ? "/account" : "/login", label: "Account", icon: UserRound },
      ].map(({ href, label, icon: Icon }) => {
        const active = pathname === href || (href !== "/" && pathname.startsWith(`${href}/`));
        return <Link key={label} aria-current={active ? "page" : undefined} className="relative" href={href}><Icon aria-hidden="true" className="size-[19px]" /><span>{label}</span>{label === "Cart" && itemCount > 0 && <span className="market-bottom-count">{itemCount > 99 ? "99+" : itemCount}</span>}</Link>;
      })}
    </nav>}
    </>
  );
}

function HeaderSearch({ className }: { className?: string }) {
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
  }
  function selectProduct(product: (typeof products)[number]) {
    if (debounced) void apiFetch("/api/search/click", { method: "POST", body: JSON.stringify({ query: debounced, product_id: product.id }) }).catch(() => undefined);
    router.push(`/products/${product.id}`);
    setFocused(false);
  }

  return (
    <div className={`relative ${className ?? ""}`}>
      <form onSubmit={(event) => { event.preventDefault(); submit(); }} role="search">
        <button type="submit" aria-label="Submit product search" className="absolute inset-y-0 left-0 grid w-11 place-items-center rounded-l-md text-primary"><Search aria-hidden="true" className="size-5" /></button>
        <input
          aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
          aria-autocomplete="list"
          aria-controls={listId}
          aria-expanded={focused && (debounced.length > 0 || recent.length > 0)}
          role="combobox"
          aria-label="Search products"
          className="market-search-field h-11 w-full rounded-md border border-transparent bg-muted pl-11 pr-4 text-base outline-none transition focus:border-primary/40 focus:ring-2 focus:ring-primary/15 sm:text-sm"
          maxLength={200}
          onBlur={() => window.setTimeout(() => setFocused(false), 140)}
          onChange={(event) => { setValue(event.target.value); setActive(-1); }}
          onFocus={() => setFocused(true)}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" && options.length) { event.preventDefault(); setActive((index) => (index + 1) % options.length); }
            if (event.key === "ArrowUp" && options.length) { event.preventDefault(); setActive((index) => index <= 0 ? options.length - 1 : index - 1); }
            if (event.key === "Escape") setFocused(false);
            if (event.key === "Enter" && active >= 0 && products[active]) { event.preventDefault(); selectProduct(products[active]); }
          }}
          placeholder="Search products and collections"
          value={value}
        />
      </form>
      {focused && (value.trim().length > 0 || recent.length > 0) && (
        <div className="absolute left-0 right-0 top-[calc(100%+8px)] z-50 max-h-[min(70vh,480px)] overflow-y-auto rounded-2xl border border-border bg-card p-2 text-card-foreground shadow-xl" id={listId} role="listbox">
          {suggestions.isFetching && <p className="px-3 py-2 text-xs text-muted-foreground">Searching…</p>}
          {suggestions.isError && <p className="px-3 py-2 text-xs text-muted-foreground">Suggestions unavailable. Press Enter to search.</p>}
          {products.map((product, index) => (
            <button aria-selected={active === index} className="flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-muted" id={`${listId}-${index}`} key={product.id} onMouseDown={(event) => event.preventDefault()} onClick={() => selectProduct(product)} role="option" type="button">
              <span className="relative size-11 shrink-0 overflow-hidden rounded-lg bg-muted">{productImageSrc(product.image_url ?? "", product.id) ? <Image alt="" className="object-cover" fill sizes="44px" src={productImageSrc(product.image_url ?? "", product.id)} unoptimized /> : null}</span>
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
