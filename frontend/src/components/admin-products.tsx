"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, LoaderCircle, Pencil, Plus, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch, ApiError, getCategories } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import { productFormSchema, type ProductFormValues } from "@/lib/schemas";
import type { Product, ProductPage, User } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

type AdminIdentity = Pick<User, "id" | "email" | "first_name" | "last_name">;
const pageSize = 20;

export function AdminProducts({ admin }: { admin: AdminIdentity }) {
  const isClient = useIsClient();
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Product | null>(null);
  const products = useQuery({
    queryKey: ["admin-products", offset],
    queryFn: () =>
      apiFetch<ProductPage>(`/api/admin/products?limit=${pageSize}&offset=${offset}`),
    enabled: isClient,
  });
  const categories = useQuery({
    queryKey: ["categories"],
    queryFn: getCategories,
    enabled: isClient,
  });
  const form = useForm<ProductFormValues>({
    resolver: zodResolver(productFormSchema),
    defaultValues: {
      name: "",
      description: "",
      tags: "",
      attributes: "{}",
      sku: "",
      price: 0,
      compare_at_price: null,
      is_active: true,
      is_published: true,
      stock_quantity: 0,
      category_id: "",
      image_url: "",
    },
  });

  const save = useMutation({
    mutationFn: async (values: ProductFormValues) => {
      const payload = {
        name: values.name,
        description: values.description.trim() || null,
        tags: values.tags.split(",").map((tag) => tag.trim()).filter(Boolean),
        attributes: JSON.parse(values.attributes) as Record<string, string>,
        sku: values.sku,
        price: values.price,
        compare_at_price: values.compare_at_price,
        is_active: values.is_active,
        is_published: values.is_published,
        ...(!editing ? { stock_quantity: values.stock_quantity } : {}),
        category_id: values.category_id || null,
        ...(editing && values.image_url.trim() === (editing.image_urls[0] ?? "")
          ? {}
          : { image_urls: values.image_url.trim() ? [values.image_url.trim()] : [] }),
      };
      return apiFetch<Product>(
        editing ? `/api/admin/products/${editing.id}` : "/api/admin/products",
        {
          method: editing ? "PATCH" : "POST",
          body: JSON.stringify(payload),
        },
      );
    },
    onSuccess: async () => {
      toast.success(editing ? "Product updated." : "Product added to the catalogue.");
      form.reset(emptyForm);
      setEditing(null);
      await queryClient.invalidateQueries({ queryKey: ["admin-products"] });
      await queryClient.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "The product couldn’t be saved."),
  });

  const remove = useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/api/admin/products/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      toast.success("Product removed.");
      await queryClient.invalidateQueries({ queryKey: ["admin-products"] });
      await queryClient.invalidateQueries({ queryKey: ["products"] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "The product couldn’t be removed."),
  });

  function editProduct(product: Product) {
    setEditing(product);
    form.reset({
      name: product.name,
      description: product.description ?? "",
      tags: (product.tags ?? []).join(", "),
      attributes: JSON.stringify(product.attributes ?? {}, null, 2),
      sku: product.sku,
      price: Number(product.price),
      compare_at_price: product.compare_at_price ? Number(product.compare_at_price) : null,
      is_active: product.is_active ?? true,
      is_published: product.is_published ?? true,
      stock_quantity: product.stock_quantity,
      category_id: product.category_id ?? "",
      image_url: product.image_urls[0] ?? "",
    });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function cancelEdit() {
    setEditing(null);
    form.reset(emptyForm);
  }

  return (
    <div className="page-container py-10 sm:py-14">
      <Link className="mb-5 inline-flex items-center gap-2 text-xs font-medium text-muted-foreground hover:text-foreground" href="/">
        <ArrowLeft className="size-4" /> Storefront
      </Link>
      <SectionHeading
        description={`Signed in as ${admin.email}. Admin access is checked by the server, not inferred from login status.`}
        eyebrow="Store administration"
        title="Product management"
      />
      <Link
        className="mb-5 inline-flex items-center gap-2 rounded-full border border-border px-4 py-2 text-sm font-medium transition hover:bg-muted"
        href="/admin/categories"
      >
        Manage categories
      </Link>

      <div className="grid gap-7 xl:grid-cols-[minmax(320px,0.78fr)_1.22fr] xl:items-start">
        <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
          <div className="mb-5 flex items-start justify-between gap-3">
            <div>
              <p className="eyebrow mb-2">{editing ? "Make it yours" : "Add to the edit"}</p>
              <h2 className="font-heading text-2xl tracking-tight">
                {editing ? "Edit product" : "New product"}
              </h2>
            </div>
            {editing && (
              <Button
                aria-label="Cancel editing"
                className="size-9 rounded-full"
                onClick={cancelEdit}
                size="icon"
                variant="ghost"
              >
                <X />
              </Button>
            )}
          </div>
          <form
            className="space-y-4"
            noValidate
            onSubmit={form.handleSubmit((values) => save.mutate(values))}
          >
            <FormInput
              error={form.formState.errors.name?.message}
              label="Product name"
              name="name"
              placeholder="The everyday object"
              register={form.register}
            />
            <FormInput
              error={form.formState.errors.sku?.message}
              label="SKU"
              name="sku"
              placeholder="ITEM-001"
              register={form.register}
            />
            <div>
              <label className="form-label" htmlFor="description">Description</label>
              <Textarea
                className="min-h-24 resize-y rounded-xl bg-background"
                id="description"
                maxLength={2000}
                placeholder="A short, considered description"
                {...form.register("description")}
              />
              {form.formState.errors.description && (
                <p className="field-error">{form.formState.errors.description.message}</p>
              )}
            </div>
            <div>
              <label className="form-label" htmlFor="tags">Search tags</label>
              <Input className="h-11 rounded-xl bg-background" id="tags" placeholder="ceramic, handmade, dining" {...form.register("tags")} />
              <p className="mt-1 text-[11px] text-muted-foreground">Separate tags with commas. Used by the similarity model.</p>
              {form.formState.errors.tags && <p className="field-error">{form.formState.errors.tags.message}</p>}
            </div>
            <div>
              <label className="form-label" htmlFor="attributes">Product attributes (JSON)</label>
              <Textarea className="min-h-20 resize-y rounded-xl bg-background font-mono text-xs" id="attributes" placeholder={'{"material":"oak","color":"natural"}'} {...form.register("attributes")} />
              {form.formState.errors.attributes && <p className="field-error">{form.formState.errors.attributes.message}</p>}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="form-label" htmlFor="price">Price (INR)</label>
                <Input
                  className="h-11 rounded-xl bg-background"
                  id="price"
                  min="0"
                  placeholder="0.00"
                  step="0.01"
                  type="number"
                  {...form.register("price", { valueAsNumber: true })}
                />
                {form.formState.errors.price && (
                  <p className="field-error">{form.formState.errors.price.message}</p>
                )}
              </div>
              <div>
                <label className="form-label" htmlFor="compare_at_price">Original price (optional)</label>
                <Input
                  className="h-11 rounded-xl bg-background"
                  id="compare_at_price"
                  min="0"
                  placeholder="Leave blank when not discounted"
                  step="0.01"
                  type="number"
                  {...form.register("compare_at_price", { setValueAs: (value) => value === "" ? null : Number(value) })}
                />
                {form.formState.errors.compare_at_price && <p className="field-error">Original price must be at least the current price.</p>}
              </div>
              {editing ? (
                <div>
                  <p className="form-label">Stock</p>
                  <Link className="inline-flex min-h-11 items-center text-sm text-primary underline" href="/admin/inventory">
                    Manage stock and movement history
                  </Link>
                </div>
              ) : (
                <div>
                  <label className="form-label" htmlFor="stock_quantity">Initial stock</label>
                  <Input
                    className="h-11 rounded-xl bg-background"
                    id="stock_quantity"
                    min="0"
                    step="1"
                    type="number"
                    {...form.register("stock_quantity", { valueAsNumber: true })}
                  />
                  {form.formState.errors.stock_quantity && (
                    <p className="field-error">{form.formState.errors.stock_quantity.message}</p>
                  )}
                </div>
              )}
            </div>
            <div>
              <label className="form-label" htmlFor="category_id">Category</label>
              <select
                className="h-11 w-full rounded-xl border border-input bg-background px-3 text-sm outline-none focus:ring-4 focus:ring-primary/10"
                id="category_id"
                {...form.register("category_id")}
              >
                <option value="">Uncategorised</option>
                {categories.data?.map((category) => (
                  <option key={category.id} value={category.id}>{category.name}</option>
                ))}
              </select>
              {categories.isError && (
                <p className="field-error">Categories couldn’t be loaded.</p>
              )}
            </div>
            <div className="flex flex-wrap gap-5">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" {...form.register("is_active")} /> Active</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" {...form.register("is_published")} /> Published in storefront</label>
            </div>
            <div>
              <label className="form-label" htmlFor="image_url">Image URL</label>
              <Input
                className="h-11 rounded-xl bg-background"
                id="image_url"
                placeholder="https://example.com/image.jpg"
                type="url"
                {...form.register("image_url")}
              />
              {form.formState.errors.image_url && (
                <p className="field-error">{form.formState.errors.image_url.message}</p>
              )}
            </div>
            <Button
              className="h-12 w-full rounded-xl"
              disabled={save.isPending}
              type="submit"
            >
              {save.isPending ? (
                <LoaderCircle className="size-4 animate-spin" />
              ) : editing ? (
                <Pencil className="size-4" />
              ) : (
                <Plus className="size-4" />
              )}
              {save.isPending ? "Saving…" : editing ? "Save changes" : "Add product"}
            </Button>
          </form>
        </section>

        <section className="min-w-0">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <p className="eyebrow mb-1">Current catalogue</p>
              <p className="text-sm text-muted-foreground">
                {products.data ? `${products.data.total} products` : "Loading products…"}
              </p>
            </div>
            <Button
              className="rounded-full"
              onClick={() => void products.refetch()}
              size="sm"
              variant="outline"
            >
              Refresh
            </Button>
          </div>

          {products.isPending ? (
            <div className="space-y-3">
              {Array.from({ length: 5 }, (_, index) => (
                <Skeleton className="h-[84px] rounded-2xl" key={index} />
              ))}
            </div>
          ) : products.isError ? (
            <EmptyState
              action={<Button onClick={() => void products.refetch()} variant="outline">Try again</Button>}
              description={products.error.message}
              error
              title="The catalogue couldn’t be loaded"
            />
          ) : products.data.items.length === 0 ? (
            <EmptyState
              description="Use the form to add the first product to your catalogue."
              title="A fresh start"
            />
          ) : (
            <>
              <div className="overflow-hidden rounded-[22px] border border-border bg-card">
                <div className="hidden grid-cols-[1fr_100px_80px_88px] gap-3 border-b border-border bg-muted/40 px-4 py-3 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground sm:grid">
                  <span>Product</span><span>Price</span><span>Stock</span><span className="text-right">Actions</span>
                </div>
                {products.data.items.map((product) => (
                  <div
                    className="grid grid-cols-[1fr_auto] items-center gap-3 border-b border-border p-4 last:border-b-0 sm:grid-cols-[1fr_100px_80px_88px]"
                    key={product.id}
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{product.name}</p>
                      <p className="mt-1 truncate text-xs text-muted-foreground">{product.sku}</p>
                    </div>
                    <span className="text-sm font-medium tabular-nums">{formatPrice(product.price)}</span>
                    <Badge className="w-fit" variant={product.stock_quantity ? "secondary" : "outline"}>
                      {product.stock_quantity}
                    </Badge>
                    <div className="col-span-2 flex justify-end gap-1 sm:col-span-1">
                      <Button
                        aria-label={`Edit ${product.name}`}
                        className="size-8 rounded-full"
                        onClick={() => editProduct(product)}
                        size="icon"
                        variant="ghost"
                      >
                        <Pencil />
                      </Button>
                      <Button
                        aria-label={`Delete ${product.name}`}
                        className="size-8 rounded-full text-muted-foreground hover:text-destructive"
                        disabled={remove.isPending}
                        onClick={() => {
                          if (window.confirm(`Remove “${product.name}” from the catalogue?`)) {
                            remove.mutate(product.id);
                          }
                        }}
                        size="icon"
                        variant="ghost"
                      >
                        <Trash2 />
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
              {products.data.total > pageSize && (
                <div className="mt-5 flex items-center justify-end gap-3">
                  <Button
                    aria-label="Previous products"
                    className="size-9 rounded-full"
                    disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - pageSize))}
                    size="icon"
                    variant="outline"
                  >
                    <ArrowLeft />
                  </Button>
                  <span className="text-xs text-muted-foreground">
                    {offset + 1}–{Math.min(offset + pageSize, products.data.total)} of {products.data.total}
                  </span>
                  <Button
                    aria-label="Next products"
                    className="size-9 rounded-full"
                    disabled={offset + pageSize >= products.data.total}
                    onClick={() => setOffset(offset + pageSize)}
                    size="icon"
                    variant="outline"
                  >
                    <ArrowRight />
                  </Button>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}

const emptyForm: ProductFormValues = {
  name: "",
  description: "",
  tags: "",
  attributes: "{}",
  sku: "",
  price: 0,
  compare_at_price: null,
  is_active: true,
  is_published: true,
  stock_quantity: 0,
  category_id: "",
  image_url: "",
};

function FormInput({
  error,
  label,
  name,
  placeholder,
  register,
}: {
  error?: string;
  label: string;
  name: "name" | "sku";
  placeholder: string;
  register: ReturnType<typeof useForm<ProductFormValues>>["register"];
}) {
  return (
    <div>
      <label className="form-label" htmlFor={name}>{label}</label>
      <Input
        className="h-11 rounded-xl bg-background"
        id={name}
        placeholder={placeholder}
        {...register(name)}
      />
      {error && <p className="field-error">{error}</p>}
    </div>
  );
}
