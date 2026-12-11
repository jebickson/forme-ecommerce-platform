"use client";

import { useQuery } from "@tanstack/react-query";
import { Dialog } from "@base-ui/react/dialog";
import { ArrowLeft, ArrowRight, RotateCcw, Search, SlidersHorizontal, X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import type { FormEvent } from "react";

import { ProductGrid } from "@/components/product-grid";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { getCategories, getProducts, getSearchSuggestions } from "@/lib/api";
import type { ProductFilters } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

const pageSize = 12;

export function CatalogExperience() {
  const searchParams = useSearchParams();
  return <CatalogExperienceContent key={searchParams.toString()} />;
}

function CatalogExperienceContent() {
  const isClient = useIsClient();
  const router = useRouter();
  const searchParams = useSearchParams();
  const query = searchParams.get("q") ?? "";
  const categoryId = searchParams.get("category_id") ?? "";
  const minPrice = searchParams.get("min_price") ?? "";
  const maxPrice = searchParams.get("max_price") ?? "";
  const subcategoryId = searchParams.get("subcategory_id") ?? "";
  const minRating = searchParams.get("min_rating") ?? "";
  const availability = searchParams.get("availability") ?? "";
  const discounted = searchParams.get("discounted") ?? "";
  const sort = searchParams.get("sort") ?? "relevance";
  const attributes = searchParams.getAll("attribute");
  const rawOffset = Number(searchParams.get("offset") ?? 0);
  const offset = Number.isSafeInteger(rawOffset) && rawOffset > 0 ? rawOffset : 0;
  const currentPage = Math.floor(offset / pageSize) + 1;
  const [search, setSearch] = useState(query);
  const [category, setCategory] = useState(categoryId);
  const [minimum, setMinimum] = useState(minPrice);
  const [maximum, setMaximum] = useState(maxPrice);
  const [subcategory, setSubcategory] = useState(subcategoryId);
  const [rating, setRating] = useState(minRating);
  const [stock, setStock] = useState(availability);
  const [saleOnly, setSaleOnly] = useState(discounted === "true");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [attributeText, setAttributeText] = useState(attributes.join(", "));
  const [filterError, setFilterError] = useState("");
  const categories = useQuery({
    queryKey: ["categories"],
    queryFn: getCategories,
    enabled: isClient,
  });

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const low = minimum.trim();
    const high = maximum.trim();
    if (low && high && Number(low) > Number(high)) {
      setFilterError("Minimum price must be lower than maximum price.");
      return;
    }
    setFilterError("");
    const params = new URLSearchParams();
    if (search.trim()) params.set("q", search.trim());
    if (category) params.set("category_id", category);
    if (low) params.set("min_price", low);
    if (high) params.set("max_price", high);
    if (subcategory) params.set("subcategory_id", subcategory);
    if (rating) params.set("min_rating", rating);
    if (stock) params.set("availability", stock);
    if (saleOnly) params.set("discounted", "true");
    if (sort !== "relevance") params.set("sort", sort);
    for (const item of attributeText.split(",").map((value) => value.trim()).filter(Boolean)) params.append("attribute", item);
    router.push(`/products${params.size ? `?${params}` : ""}`);
    setFiltersOpen(false);
  }

  function goToPage(page: number) {
    const params = new URLSearchParams(searchParams.toString());
    const nextOffset = (page - 1) * pageSize;
    if (nextOffset) params.set("offset", String(nextOffset));
    else params.delete("offset");
    router.push(`/products${params.size ? `?${params}` : ""}`);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const filters = {
    q: query || undefined,
    category_id: categoryId || undefined,
    min_price: minPrice || undefined,
    max_price: maxPrice || undefined,
    subcategory_id: subcategoryId || undefined,
    min_rating: minRating ? Number(minRating) : undefined,
    availability: (availability || undefined) as ProductFilters["availability"],
    discounted: discounted === "true" ? true : undefined,
    sort: sort as ProductFilters["sort"],
    attribute: attributes.length ? attributes : undefined,
    offset,
    limit: pageSize,
  };
  const results = useQuery({
    queryKey: ["products", filters],
    queryFn: ({ signal }) => getProducts(filters, signal),
    enabled: isClient,
  });
  const alternatives = useQuery({
    queryKey: ["search-suggestions", "empty-results", query],
    queryFn: ({ signal }) => getSearchSuggestions(query, signal),
    enabled: isClient && query.trim().length >= 2 && results.data?.total === 0,
    staleTime: 30_000,
  });
  const paramsLabel = query ? `Results for “${query}”` : "All products";
  const activeChips = [
    query ? ["q", `Search: ${query}`] : null,
    categoryId ? ["category_id", `Category: ${categories.data?.find((item) => item.id === categoryId)?.name ?? "selected"}`] : null,
    subcategoryId ? ["subcategory_id", `Subcategory: ${categories.data?.find((item) => item.id === subcategoryId)?.name ?? "selected"}`] : null,
    minPrice ? ["min_price", `From ₹${minPrice}`] : null,
    maxPrice ? ["max_price", `To ₹${maxPrice}`] : null,
    minRating ? ["min_rating", `${minRating}+ stars`] : null,
    availability ? ["availability", availability === "in_stock" ? "In stock" : "Out of stock"] : null,
    discounted === "true" ? ["discounted", "On sale"] : null,
    ...attributes.map((value) => ["attribute", value]),
  ].filter((item): item is string[] => Boolean(item));

  const filterForm = (
        <form
          className="grid gap-3"
          onSubmit={applyFilters}
        >
          <label className="relative">
            <span className="sr-only">Search products</span>
            <Search className="absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              className="h-11 rounded-xl border-0 bg-muted/55 pl-10 shadow-none"
              maxLength={200}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search by name or keyword"
              value={search}
            />
          </label>
          <label className="relative">
            <span className="sr-only">Filter by category</span>
            {categories.isPending ? (
              <Skeleton className="h-11 rounded-xl" />
            ) : (
              <select
                className="h-11 w-full rounded-xl border-0 bg-muted/55 px-3 text-sm text-foreground outline-none transition focus:ring-4 focus:ring-primary/10"
                onChange={(event) => setCategory(event.target.value)}
                value={category}
              >
                <option value="">All categories</option>
                {categories.data?.map((item) => (
                  <option key={item.id} value={item.id}>{item.name}</option>
                ))}
              </select>
            )}
          </label>
          <label>
            <span className="sr-only">Filter by subcategory</span>
            <select className="h-11 w-full rounded-xl border-0 bg-muted/55 px-3 text-sm" onChange={(event) => setSubcategory(event.target.value)} value={subcategory}>
              <option value="">All subcategories</option>
              {categories.data?.filter((item) => item.parent_id).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <fieldset className="grid grid-cols-2 gap-2">
            <legend className="mb-1.5 text-xs font-semibold text-muted-foreground">Price range</legend>
            <label><span className="sr-only">Minimum price</span><Input className="h-11 rounded-md bg-muted/55" min="0" onChange={(event) => setMinimum(event.target.value)} placeholder="Min ₹" step="0.01" type="number" value={minimum} /></label>
            <label><span className="sr-only">Maximum price</span><Input className="h-11 rounded-md bg-muted/55" min="0" onChange={(event) => setMaximum(event.target.value)} placeholder="Max ₹" step="0.01" type="number" value={maximum} /></label>
          </fieldset>
          <label>
            <span className="sr-only">Minimum customer rating</span>
            <select className="h-11 w-full rounded-xl border-0 bg-muted/55 px-3 text-sm" onChange={(event) => setRating(event.target.value)} value={rating}>
              <option value="">Any rating</option>
              {[5, 4, 3, 2, 1].map((item) => <option key={item} value={item}>{item}+ stars ({results.data?.facets?.ratings?.find((facet) => facet.rating === item)?.count ?? 0})</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">Availability</span>
            <select className="h-11 w-full rounded-xl border-0 bg-muted/55 px-3 text-sm" onChange={(event) => setStock(event.target.value)} value={stock}>
              <option value="">Any availability</option><option value="in_stock">In stock ({results.data?.facets?.availability?.in_stock ?? 0})</option><option value="out_of_stock">Out of stock ({results.data?.facets?.availability?.out_of_stock ?? 0})</option>
            </select>
          </label>
          <label className="flex items-center gap-2 px-2 text-sm">
            <input checked={saleOnly} onChange={(event) => setSaleOnly(event.target.checked)} type="checkbox" /> On sale ({results.data?.facets?.discounted ?? 0})
          </label>
          <label>
            <span className="sr-only">Product attributes, key:value</span>
            <Input className="h-11 rounded-xl border-0 bg-muted/55 shadow-none" onChange={(event) => setAttributeText(event.target.value)} placeholder="Attributes e.g. color:oak" value={attributeText} />
          </label>
          <Button className="h-11 rounded-md px-5" type="submit">
            Apply filters
          </Button>
          {filterError && (
            <p role="alert" className="text-xs text-destructive">
              {filterError}
            </p>
          )}
        </form>
  );

  return (
    <div className="page-container grid items-start gap-4 py-5 sm:py-7 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <aside aria-label="Product filters" className="market-panel sticky top-21 hidden p-4 lg:block">
        <h2 className="mb-4 flex items-center gap-2 text-base font-bold"><SlidersHorizontal aria-hidden="true" className="size-4 text-primary" /> Filters</h2>
        {filterForm}
      </aside>
      <div className="min-w-0 space-y-4">
      <div className="market-panel flex flex-wrap items-center justify-between gap-2 p-3 sm:p-4">
        <div className="min-w-0 flex-1 basis-full sm:basis-0">
          <h1 className="text-2xl font-bold tracking-tight break-words">{paramsLabel}</h1>
          <p aria-live="polite" className="mt-1 text-sm text-muted-foreground">{results.isPending ? "Searching…" : results.isError ? "Results temporarily unavailable" : `${results.data?.total ?? 0} products`}</p>
        </div>
        <Dialog.Root open={filtersOpen} onOpenChange={setFiltersOpen}>
          <Dialog.Trigger render={<Button className="min-h-10 lg:hidden" variant="outline" />}><SlidersHorizontal aria-hidden="true" /> Filters {activeChips.length > 0 && `(${activeChips.length})`}</Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Backdrop className="fixed inset-0 z-50 bg-slate-950/50" />
            <Dialog.Popup className="fixed inset-y-0 left-0 z-[51] w-[min(92vw,22rem)] overflow-y-auto border-r border-border bg-card p-5 shadow-xl">
              <div className="mb-5 flex items-center justify-between gap-3">
                <Dialog.Title className="text-xl font-bold">Product filters</Dialog.Title>
                <Dialog.Close aria-label="Close product filters" render={<Button className="size-10" size="icon" variant="ghost" />}><X /></Dialog.Close>
              </div>
              {filterForm}
            </Dialog.Popup>
          </Dialog.Portal>
        </Dialog.Root>
        <label className="flex items-center gap-2 text-sm font-medium">
          <span>Sort by</span>
          <select aria-label="Sort products" className="min-h-10 min-w-0 rounded-md border border-border bg-card px-2 text-sm" value={sort} onChange={(event) => {
            const params = new URLSearchParams(searchParams.toString());
            if (event.target.value === "relevance") params.delete("sort");
            else params.set("sort", event.target.value);
            params.delete("offset");
            router.push(`/products${params.size ? `?${params}` : ""}`);
          }}>
            <option value="relevance">Relevance</option><option value="price_asc">Price: low to high</option><option value="price_desc">Price: high to low</option><option value="newest">Newest</option><option value="popularity">Popularity</option><option value="rating">Top rated</option>
          </select>
        </label>
        {(query || categoryId || minPrice || maxPrice || subcategoryId || minRating || availability || discounted || sort !== "relevance" || attributes.length > 0) && (
          <Button
            className="h-9 rounded-full text-xs"
            onClick={() => {
              setSearch("");
              setCategory("");
              setMinimum("");
              setMaximum("");
              setSubcategory("");
              setRating("");
              setStock("");
              setSaleOnly(false);
              setAttributeText("");
              setFilterError("");
              router.push("/products");
            }}
            size="sm"
            variant="ghost"
          >
            <RotateCcw className="size-3.5" /> Clear filters
          </Button>
        )}
      </div>
      {activeChips.length > 0 && <div className="mb-5 flex flex-wrap gap-2">{activeChips.map(([key, label]) => <button className="rounded-full border border-primary/30 bg-primary/5 px-3 py-1.5 text-xs text-foreground hover:bg-primary/10" key={`${key}:${label}`} onClick={() => {
        const params = new URLSearchParams(searchParams.toString());
        if (key === "attribute") {
          const remaining = params.getAll("attribute").filter((value) => value !== label);
          params.delete("attribute");
          remaining.forEach((value) => params.append("attribute", value));
        } else params.delete(key);
        params.delete("offset");
        router.push(`/products${params.size ? `?${params}` : ""}`);
      }} type="button">{label} <span aria-hidden="true">×</span></button>)}</div>}

      {results.data?.facets?.categories?.length ? (
        <div aria-label="Category result counts" className="mb-5 flex flex-wrap gap-2">
          {results.data.facets.categories.map((facet) => (
            <button className="rounded-full border border-border px-3 py-1.5 text-xs text-muted-foreground transition hover:border-primary hover:text-foreground" key={facet.id} onClick={() => {
              const params = new URLSearchParams(searchParams.toString());
              params.set(facet.parent_id ? "subcategory_id" : "category_id", facet.id);
              params.delete("offset");
              router.push(`/products?${params.toString()}`);
            }} type="button">
              {facet.name} · {facet.count}
            </button>
          ))}
        </div>
      ) : null}

      <ProductGrid
        columns={4}
        emptyDescription="Try a different search or remove one of your filters."
        emptyTitle="No products match those filters"
        filters={filters}
      />
      {results.data?.total === 0 && (alternatives.data?.trending.length || alternatives.data?.products.length) ? (
        <section aria-label="Search suggestions" className="mt-8 rounded-2xl border border-border bg-card p-5">
          <h2 className="font-heading text-xl">Try one of these</h2>
          {alternatives.data.trending.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{alternatives.data.trending.map((item) => <button className="rounded-full border border-border px-3 py-1.5 text-xs hover:border-primary" key={item.query} onClick={() => router.push(`/products?q=${encodeURIComponent(item.query)}`)} type="button">{item.query}</button>)}</div>}
          {alternatives.data.products.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{alternatives.data.products.map((item) => <button className="rounded-full bg-muted px-3 py-1.5 text-xs hover:text-primary" key={item.id} onClick={() => router.push(`/products/${item.id}`)} type="button">{item.name}</button>)}</div>}
        </section>
      ) : null}

      <CatalogPagination
        currentPage={currentPage}
        onChange={goToPage}
        pageSize={pageSize}
        query={filters}
      />
      </div>
    </div>
  );
}

function CatalogPagination({
  currentPage,
  onChange,
  pageSize,
  query,
}: {
  currentPage: number;
  onChange: (page: number) => void;
  pageSize: number;
  query: ProductFilters;
}) {
  const isClient = useIsClient();
  const result = useQuery({
    queryKey: ["products", query],
    queryFn: ({ signal }) => getProducts(query, signal),
    enabled: isClient,
  });
  if (!result.data || result.data.total <= pageSize) return null;

  const totalPages = Math.ceil(result.data.total / pageSize);
  return (
    <nav aria-label="Product pages" className="mt-10 flex items-center justify-center gap-3">
      <Button
        aria-label="Previous page"
        className="rounded-full"
        disabled={currentPage <= 1}
        onClick={() => onChange(currentPage - 1)}
        size="icon"
        variant="outline"
      >
        <ArrowLeft />
      </Button>
      <span className="min-w-24 text-center text-sm text-muted-foreground">
        Page {currentPage} of {totalPages}
      </span>
      <Button
        aria-label="Next page"
        className="rounded-full"
        disabled={currentPage >= totalPages}
        onClick={() => onChange(currentPage + 1)}
        size="icon"
        variant="outline"
      >
        <ArrowRight />
      </Button>
    </nav>
  );
}
