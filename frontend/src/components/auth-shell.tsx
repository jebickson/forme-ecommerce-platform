import Link from "next/link";
import { Heart, Package, ShoppingCart } from "lucide-react";
import type { ReactNode } from "react";

export function AuthShell({
  eyebrow,
  title,
  description,
  children,
  footer,
  admin = false,
}: {
  eyebrow: string;
  title: string;
  description: string;
  children: ReactNode;
  footer: ReactNode;
  admin?: boolean;
}) {
  return (
    <div className="page-container max-w-[850px] py-7 sm:py-10">
      <div className="market-auth market-panel grid md:grid-cols-[0.82fr_1fr]">
        <div className="market-auth-banner flex flex-col justify-between gap-6 p-5 md:p-9">
          <div>
            <Link className="text-[1.55rem] font-bold tracking-[-0.07em] md:text-3xl" href="/">jebicksonshop<span className="text-yellow-300">.</span></Link>
            <p className="mt-2 text-sm font-medium text-blue-100 md:mt-5">{eyebrow}</p>
          </div>
          {!admin && <ul className="hidden space-y-4 text-sm font-medium text-blue-50 md:block">
            <li className="flex items-center gap-3"><Package aria-hidden="true" className="size-5 text-yellow-200" /> Track your orders</li>
            <li className="flex items-center gap-3"><Heart aria-hidden="true" className="size-5 text-yellow-200" /> Save products to your wishlist</li>
            <li className="flex items-center gap-3"><ShoppingCart aria-hidden="true" className="size-5 text-yellow-200" /> Check out with saved addresses</li>
          </ul>}
        </div>
        <div className="min-w-0 p-5 sm:p-8">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">{description}</p>
          <div className="mt-5">{children}</div>
          <div className="mt-6 border-t border-border pt-4 text-center text-sm text-muted-foreground">{footer}</div>
        </div>
      </div>
    </div>
  );
}
