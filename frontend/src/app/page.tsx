import Image from "next/image";
import Link from "next/link";
import { ArrowDownRight, ArrowRight, ArrowUpRight, Sparkles } from "lucide-react";

import { CategoryCards } from "@/components/category-cards";
import { ProductGrid } from "@/components/product-grid";
import { SectionHeading } from "@/components/section-heading";
import { RecommendationShelf } from "@/components/recommendation-shelf";
import { Button } from "@/components/ui/button";

export default function HomePage() {
  return (
    <>
      <section className="page-container grid gap-8 pb-14 pt-8 sm:pb-20 sm:pt-12 lg:grid-cols-[0.88fr_1.12fr] lg:items-center lg:gap-14 lg:pb-24 lg:pt-14">
        <div className="relative z-10 py-3 lg:py-8">
          <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-border bg-card/80 px-3 py-1.5 text-xs font-medium text-muted-foreground">
            <Sparkles aria-hidden="true" className="size-3.5 text-primary" />
            A quieter kind of everyday
          </div>
          <h1 className="max-w-[620px] font-heading text-[3.55rem] leading-[0.99] tracking-[-0.065em] sm:text-6xl lg:text-[5.15rem]">
            Keep the things
            <br />
            that <span className="italic text-primary">feel like you.</span>
          </h1>
          <p className="mt-6 max-w-[440px] text-base leading-7 text-muted-foreground sm:text-lg sm:leading-8">
            Thoughtful objects, considered materials, and small details that make
            the everyday feel a little more like your own.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button
              className="h-12 rounded-full px-6 text-sm"
              nativeButton={false}
              render={<Link href="/products" />}
            >
              Explore the collection <ArrowRight className="ml-1 size-4" />
            </Button>
            <Link
              className="inline-flex h-12 items-center gap-2 rounded-full px-4 text-sm font-medium text-muted-foreground transition hover:text-foreground"
              href="/categories"
            >
              Browse categories <ArrowDownRight className="size-4" />
            </Link>
          </div>
          <div className="mt-12 flex items-center gap-4 border-t border-border pt-5">
            <div className="flex -space-x-2">
              {["bg-[#c3a78a]", "bg-[#9eaa8f]", "bg-[#d6bd9f]"].map((tone) => (
                <span
                  aria-hidden="true"
                  className={`size-8 rounded-full border-2 border-background ${tone}`}
                  key={tone}
                />
              ))}
            </div>
            <p className="text-xs leading-5 text-muted-foreground">
              Made to be lived with
              <br />
              <span className="font-medium text-foreground">and loved for longer.</span>
            </p>
          </div>
        </div>

        <div className="relative min-h-[370px] overflow-hidden rounded-[30px] sm:min-h-[500px] lg:min-h-[580px]">
          <Image
            alt="A calm, sunlit still life with a sculptural vase, greenery and warm wood"
            className="object-cover"
            fill
            priority
            sizes="(max-width: 1024px) 100vw, 56vw"
            src="/editorial-still-life.svg"
          />
          <div className="absolute inset-x-4 bottom-4 flex items-end justify-between gap-4 rounded-2xl border border-white/40 bg-white/70 p-4 shadow-lg backdrop-blur-md sm:inset-x-6 sm:bottom-6 sm:p-5">
            <div>
              <p className="eyebrow text-primary">The slower edit</p>
              <p className="mt-1 font-heading text-xl tracking-tight sm:text-2xl">
                A home, more your own.
              </p>
            </div>
            <Link
              aria-label="Explore the collection"
              className="flex size-11 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground transition hover:scale-105"
              href="/products"
            >
              <ArrowUpRight aria-hidden="true" className="size-5" />
            </Link>
          </div>
        </div>
      </section>

      <section className="border-y border-border bg-card/45 py-5">
        <div className="page-container grid grid-cols-2 gap-4 text-center sm:grid-cols-4 sm:gap-2">
          {[
            ["01", "Less, but better"],
            ["02", "Honest materials"],
            ["03", "Everyday by design"],
            ["04", "Room to be yourself"],
          ].map(([number, label]) => (
            <div className="flex items-center justify-center gap-2.5" key={number}>
              <span className="font-mono text-[10px] text-primary">{number}</span>
              <span className="text-[11px] font-medium tracking-wide sm:text-xs">
                {label}
              </span>
            </div>
          ))}
        </div>
      </section>

      <section className="page-container py-16 sm:py-20">
        <SectionHeading
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/categories" />}
              variant="outline"
            >
              All categories <ArrowRight className="ml-1 size-4" />
            </Button>
          }
          description="Start with the corner of your home that’s calling for a little more intention."
          eyebrow="Find your focus"
          title="Made for the spaces you live in"
        />
        <CategoryCards />
      </section>

      <section className="bg-card/50 py-16 sm:py-20">
        <div className="page-container">
          <SectionHeading
            action={
              <Button
                className="rounded-full"
                nativeButton={false}
                render={<Link href="/products" />}
                variant="outline"
              >
                View everything <ArrowRight className="ml-1 size-4" />
              </Button>
            }
            description="Useful, beautiful, and never just for show. Meet a few of our current favourites."
            eyebrow="The considered edit"
            title="Good things, for every day"
          />
          <ProductGrid
            columns={4}
            emptyDescription="Products from the live collection will appear here as soon as they’re available."
            filters={{ limit: 4, offset: 0 }}
            emptyTitle="The first edit is on its way"
          />
        </div>
      </section>

      <RecommendationShelf mode="home" description="A small edit shaped by what you browse, save and have enjoyed before." />
      <RecommendationShelf mode="recently-viewed" />

      <section className="page-container py-16 sm:py-20" id="story" aria-label="About JebicksonShop">
        <div className="grid gap-8 rounded-[30px] bg-primary px-6 py-10 text-primary-foreground sm:px-10 sm:py-14 lg:grid-cols-[1fr_auto] lg:items-end lg:px-14">
          <div className="max-w-2xl">
            <p className="mb-4 text-xs font-semibold uppercase tracking-[0.18em] text-primary-foreground/70">
              A little less noise
            </p>
            <h2 className="font-heading text-3xl leading-tight tracking-[-0.04em] sm:text-5xl">
              The best things don’t ask for attention.
              <span className="block italic text-primary-foreground/75">
                They earn a place.
              </span>
            </h2>
          </div>
          <Button
            className="h-12 rounded-full bg-background px-6 text-foreground hover:bg-background/90"
            nativeButton={false}
            render={<Link href="/products" />}
          >
            Find your everyday <ArrowRight className="ml-1 size-4" />
          </Button>
        </div>
      </section>
    </>
  );
}
