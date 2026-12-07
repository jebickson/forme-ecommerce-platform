import Link from "next/link";
import type { ReactNode } from "react";

export function AuthShell({
  eyebrow,
  title,
  description,
  children,
  footer,
}: {
  eyebrow: string;
  title: string;
  description: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div className="page-container grid min-h-[72vh] items-center gap-10 py-12 lg:grid-cols-[0.8fr_1.2fr] lg:py-16">
      <div className="hidden max-w-md lg:block">
        <Link className="font-heading text-4xl font-semibold tracking-[-0.08em]" href="/">
          jebicksonshop<span className="text-primary">.</span>
        </Link>
        <p className="eyebrow mb-4 mt-12">{eyebrow}</p>
        <p className="font-heading text-4xl leading-[1.1] tracking-[-0.045em]">
          Make room for the things that matter.
        </p>
        <p className="mt-4 max-w-sm text-sm leading-7 text-muted-foreground">
          Good things are better when they feel like yours. Sign in to pick up where you left off.
        </p>
        <div className="mt-10 flex items-center gap-3 text-xs text-muted-foreground">
          <span className="size-2 rounded-full bg-primary" />
          Your details stay private and protected
        </div>
      </div>
      <div className="mx-auto w-full max-w-[470px] rounded-[28px] border border-border bg-card p-6 shadow-[0_20px_70px_-45px_rgba(47,58,43,.32)] sm:p-9">
        <div className="mb-7 lg:hidden">
          <Link className="font-heading text-3xl font-semibold tracking-[-0.08em]" href="/">
            jebicksonshop<span className="text-primary">.</span>
          </Link>
        </div>
        <p className="eyebrow mb-3">{eyebrow}</p>
        <h1 className="font-heading text-3xl tracking-[-0.05em] sm:text-4xl">{title}</h1>
        <p className="mt-3 text-sm leading-6 text-muted-foreground">{description}</p>
        <div className="mt-7">{children}</div>
        <div className="mt-7 border-t border-border pt-5 text-center text-sm text-muted-foreground">
          {footer}
        </div>
      </div>
    </div>
  );
}
