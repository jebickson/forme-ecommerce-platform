import { Headset, Package, ShoppingCart } from "lucide-react";
import Link from "next/link";

const footerLinks = [
  { title: "Shop", links: [["All products", "/products"], ["Categories", "/categories"], ["New arrivals", "/products?sort=newest"], ["Wishlist", "/wishlist"]] },
  { title: "My account", links: [["My profile", "/account"], ["My Orders", "/orders"], ["Notifications", "/notifications"], ["Shopping cart", "/cart"]] },
  { title: "Help", links: [["Customer support", "/support"], ["Track an order", "/orders"], ["Returns & refunds", "/orders"], ["About JebicksonShop", "/about"]] },
];

export function SiteFooter() {
  return (
    <footer className="mt-10 border-t border-border bg-card sm:mt-14">
      <div className="border-b border-border bg-muted/55">
        <div className="page-container flex flex-wrap items-center justify-center gap-x-7 gap-y-2 py-3 text-xs font-semibold sm:justify-between sm:text-sm">
          <Link className="inline-flex min-h-9 items-center gap-2 hover:text-primary" href="/orders"><Package aria-hidden="true" className="size-4 text-primary" /> Track your orders</Link>
          <Link className="inline-flex min-h-9 items-center gap-2 hover:text-primary" href="/cart"><ShoppingCart aria-hidden="true" className="size-4 text-primary" /> View your cart</Link>
          <Link className="inline-flex min-h-9 items-center gap-2 hover:text-primary" href="/support"><Headset aria-hidden="true" className="size-4 text-primary" /> Get help</Link>
        </div>
      </div>
      <div className="page-container grid grid-cols-2 gap-5 py-7 sm:grid-cols-[1.35fr_1fr_1fr_1fr] sm:gap-6 sm:py-9">
        <div className="col-span-2 sm:col-span-1">
          <Link className="market-logo text-2xl font-bold tracking-[-0.08em] text-primary" href="/">jebicksonshop<span className="market-logo-dot">.</span></Link>
          <p className="mt-2 max-w-[25ch] text-sm leading-6 text-muted-foreground">Furniture, homewares and everyday essentials.</p>
        </div>
        {footerLinks.map(({ title, links }) => <div key={title}>
          <p className="mb-2.5 text-sm font-bold">{title}</p>
          <ul className="grid gap-2 text-sm text-muted-foreground">{links.map(([label, href]) => <li key={label}><Link className="hover:text-primary hover:underline" href={href}>{label}</Link></li>)}</ul>
        </div>)}
      </div>
      <div className="page-container border-t border-border py-4 text-xs text-muted-foreground">© JebicksonShop</div>
    </footer>
  );
}
