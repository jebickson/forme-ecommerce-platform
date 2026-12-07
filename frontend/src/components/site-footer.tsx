import { ArrowUpRight } from "lucide-react";
import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="mt-20 border-t border-border bg-muted/35">
      <div className="page-container grid gap-10 py-12 md:grid-cols-[1.4fr_1fr_1fr] md:py-16">
        <div>
          <Link className="font-heading text-3xl font-semibold tracking-[-0.08em]" href="/">
            jebicksonshop<span className="text-primary">.</span>
          </Link>
          <p className="mt-4 max-w-sm text-sm leading-6 text-muted-foreground">
            Considered essentials for quieter, more intentional everyday living.
          </p>
        </div>
        <div>
          <p className="eyebrow mb-4">Explore</p>
          <div className="grid gap-3 text-sm text-muted-foreground">
            <Link className="hover:text-foreground" href="/products">Shop all</Link>
            <Link className="hover:text-foreground" href="/categories">Categories</Link>
            <Link className="hover:text-foreground" href="/account">Your account</Link>
            <Link className="hover:text-foreground" href="/about">About JebicksonShop</Link>
          </div>
        </div>
        <div>
          <p className="eyebrow mb-4">A note from us</p>
          <p className="text-sm leading-6 text-muted-foreground">
            Good design should feel as natural as the things you use every day.
          </p>
          <Link
            className="mt-4 inline-flex items-center gap-1 text-sm font-medium"
            href="/products"
          >
            Find your everyday <ArrowUpRight className="size-4" />
          </Link>
        </div>
      </div>
      <div className="page-container flex flex-col gap-2 border-t border-border/70 py-5 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
        <span>© JebicksonShop</span>
        <span>Thoughtful design, for everyday living.</span>
      </div>
    </footer>
  );
}
