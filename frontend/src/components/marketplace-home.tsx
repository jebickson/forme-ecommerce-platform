"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronLeft, ChevronRight, Grid2X2, Layers3 } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useState } from "react";

import { ProductShelf } from "@/components/product-grid";
import { Skeleton } from "@/components/ui/skeleton";
import { getCategories } from "@/lib/api";
import { productImageSrc } from "@/lib/product-image";
import type { Category } from "@/lib/types";

const categoryPhotos: Record<string, string> = {
  furniture: "/product-images/furniture.jpg",
  "home decor": "/product-images/home-decor.jpg",
  kitchenware: "/product-images/kitchenware.jpg",
  lighting: "/product-images/lighting.jpg",
  stationery: "/product-images/stationery.jpg",
  accessories: "/product-images/accessories.jpg",
};

const banners = [
  { title: "Find your home favourites", description: "Shop furniture, lighting, home décor and everyday essentials.", label: "Shop all products", image: categoryPhotos.furniture, href: "/products" },
  { title: "A fresh look for your space", description: "Explore the latest additions to the shop.", label: "Shop new arrivals", image: categoryPhotos["home decor"], href: "/products?sort=newest" },
  { title: "Find more to love", description: "Browse collections for the way you live.", label: "Browse categories", image: categoryPhotos.lighting, href: "/categories" },
];

export function CategoryTile({ category, expanded = false }: { category: Category; expanded?: boolean }) {
  const [failed, setFailed] = useState(false);
  const knownPhoto = categoryPhotos[category.name.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "")];
  const source = failed ? knownPhoto : productImageSrc(category.image_url ?? "") || knownPhoto;
  return (
    <Link className={expanded ? "market-panel group grid min-w-0 gap-2 p-2 hover:border-primary sm:p-3" : "category-tile group"} href={`/categories/${category.id}`}>
      <span className={expanded ? "relative grid aspect-[1.45] place-items-center overflow-hidden rounded-md bg-muted" : "category-tile-image"}>
        {source ? <Image alt="" className="object-cover transition group-hover:scale-105" fill sizes={expanded ? "(max-width: 640px) 48vw, 25vw" : "82px"} src={source} unoptimized={!source.startsWith("/product-images/")} onError={() => setFailed(true)} /> : <Layers3 aria-hidden="true" className="size-6 text-primary" />}
      </span>
      <span className={expanded ? "px-1 pb-1 text-sm font-semibold sm:text-base" : undefined}>{category.name}{expanded && category.description && <span className="mt-1 line-clamp-2 text-xs font-normal text-muted-foreground">{category.description}</span>}</span>
    </Link>
  );
}

export function MarketplaceHome() {
  const categories = useQuery({ queryKey: ["categories"], queryFn: getCategories });
  const [slide, setSlide] = useState(0);
  const active = banners[slide];

  function move(step: number) {
    setSlide((previous) => (previous + step + banners.length) % banners.length);
  }

  return (
    <div className="page-container space-y-4 sm:space-y-5">
      <nav className="market-panel category-strip" aria-label="Shop by category">
        <Link className="category-tile" href="/products">
          <span className="category-tile-image bg-primary/10 text-primary"><Grid2X2 aria-hidden="true" className="size-6" /></span>
          <span>Shop all</span>
        </Link>
        {categories.isPending && Array.from({ length: 5 }, (_, index) => <span className="category-tile" aria-hidden="true" key={index}><Skeleton className="size-[60px] rounded-xl sm:size-[76px]" /><Skeleton className="h-3 w-14" /></span>)}
        {categories.data?.filter((category) => !category.parent_id).map((category) => <CategoryTile category={category} key={category.id} />)}
        {categories.isError && <span className="self-center px-3 text-sm text-muted-foreground">Categories are temporarily unavailable.</span>}
      </nav>

      <section aria-label="Shop highlights" aria-roledescription="carousel" className="market-hero">
        <div className="market-hero-photo">
          <Image alt="" fill className="object-cover" src={active.image} sizes="(max-width: 640px) 50vw, (max-width: 1280px) 55vw, 690px" preload={slide === 0} />
        </div>
        <div className="market-hero-content" aria-live="polite">
          <h1 className="max-w-[16ch] text-[clamp(1.65rem,5.1vw,3.6rem)] font-extrabold leading-[1.02] tracking-[-0.055em] text-balance">{active.title}</h1>
          <p className="mt-3 max-w-[32ch] text-xs leading-relaxed text-blue-50 sm:mt-4 sm:text-base">{active.description}</p>
          <Link className="market-hero-cta mt-4 inline-flex min-h-10 items-center gap-2 rounded-md px-3.5 text-xs font-bold sm:mt-6 sm:min-h-11 sm:px-4 sm:text-sm" href={active.href}>{active.label}<ArrowRight aria-hidden="true" className="size-4" /></Link>
        </div>
        <div className="market-hero-controls" aria-label="Banner navigation">
          <button aria-label="Previous banner" className="market-hero-control" onClick={() => move(-1)} type="button"><ChevronLeft aria-hidden="true" className="size-5" /></button>
          {banners.map((banner, index) => <button aria-label={`Show banner ${index + 1}: ${banner.title}`} aria-current={slide === index ? "true" : undefined} className="market-hero-dot" onClick={() => setSlide(index)} type="button" key={banner.title}><span /></button>)}
          <button aria-label="Next banner" className="market-hero-control" onClick={() => move(1)} type="button"><ChevronRight aria-hidden="true" className="size-5" /></button>
        </div>
      </section>
    </div>
  );
}

export function MarketplaceCollections() {
  const { data } = useQuery({ queryKey: ["categories"], queryFn: getCategories });
  const furniture = data?.find(({ name }) => /furniture/i.test(name));
  const home = data?.find(({ name }) => /home|living|d[eé]cor/i.test(name) && name !== furniture?.name);

  return (
    <>
      {furniture && <ProductShelf title={furniture.name} filters={{ category_id: furniture.id, limit: 6 }} href={`/categories/${furniture.id}`} optional />}
      {home && <ProductShelf title="Home & living" filters={{ category_id: home.id, limit: 6 }} href={`/categories/${home.id}`} optional />}
    </>
  );
}
