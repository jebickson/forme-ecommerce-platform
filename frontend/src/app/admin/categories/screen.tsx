"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LoaderCircle, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, apiFetch, getCategories } from "@/lib/api";
import type { Category } from "@/lib/types";
import { useIsClient } from "@/lib/use-is-client";

const categorySchema = z.object({
  name: z.string().trim().min(1).max(120),
  description: z.string().max(500),
  image_url: z.string().trim().refine(
    (value) => !value || /^https?:\/\/\S+$/i.test(value),
    "Use an HTTP or HTTPS image URL.",
  ),
  parent_id: z.string(),
});

type CategoryValues = z.infer<typeof categorySchema>;
const emptyValues: CategoryValues = { name: "", description: "", image_url: "", parent_id: "" };

export default function AdminCategoriesPage() {
  const isClient = useIsClient();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<Category | null>(null);
  const categories = useQuery({
    queryKey: ["admin-categories"],
    queryFn: getCategories,
    enabled: isClient,
  });
  const form = useForm<CategoryValues>({
    resolver: zodResolver(categorySchema),
    defaultValues: emptyValues,
  });
  const save = useMutation({
    mutationFn: (values: CategoryValues) =>
      apiFetch<Category>(
        editing ? `/api/admin/categories/${editing.id}` : "/api/admin/categories",
        {
          method: editing ? "PATCH" : "POST",
          body: JSON.stringify({
            name: values.name,
            description: values.description.trim() || null,
            image_url: values.image_url.trim() || null,
            parent_id: values.parent_id || null,
          }),
        },
      ),
    onSuccess: async () => {
      toast.success(editing ? "Category updated." : "Category created.");
      setEditing(null);
      form.reset(emptyValues);
      await queryClient.invalidateQueries({ queryKey: ["admin-categories"] });
      await queryClient.invalidateQueries({ queryKey: ["categories"] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Category could not be saved."),
  });
  const remove = useMutation({
    mutationFn: (category: Category) =>
      apiFetch<void>(`/api/admin/categories/${category.id}`, { method: "DELETE" }),
    onSuccess: async () => {
      toast.success("Category removed.");
      await queryClient.invalidateQueries({ queryKey: ["admin-categories"] });
      await queryClient.invalidateQueries({ queryKey: ["categories"] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Category could not be removed."),
  });

  function edit(category: Category) {
    setEditing(category);
    form.reset({
      name: category.name,
      description: category.description ?? "",
      image_url: category.image_url ?? "",
      parent_id: category.parent_id ?? "",
    });
  }

  return (
    <div>
      <p className="eyebrow mb-2">Catalogue</p>
      <h1 className="font-heading text-3xl tracking-tight sm:text-4xl">Categories</h1>
      <p className="mt-2 text-sm text-muted-foreground">
        Organize product collections and add a category image URL.
      </p>
      <form
        className="mt-6 grid gap-4 rounded-2xl border border-border bg-background p-5 sm:grid-cols-2"
        onSubmit={form.handleSubmit((values) => save.mutate(values))}
      >
        <div>
          <label className="form-label" htmlFor="category-name">Name</label>
          <Input id="category-name" {...form.register("name")} />
          {form.formState.errors.name && <p className="field-error">{form.formState.errors.name.message}</p>}
        </div>
        <div>
          <label className="form-label" htmlFor="category-image">Image URL</label>
          <Input id="category-image" type="url" {...form.register("image_url")} />
          {form.formState.errors.image_url && <p className="field-error">{form.formState.errors.image_url.message}</p>}
        </div>
        <div>
          <label className="form-label" htmlFor="category-parent">Parent category</label>
          <select className="h-10 w-full rounded-xl border border-border bg-background px-3 text-sm" id="category-parent" {...form.register("parent_id")}>
            <option value="">Top-level category</option>
            {categories.data?.filter((item) => item.id !== editing?.id && !item.parent_id).map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </div>
        <div className="sm:col-span-2">
          <label className="form-label" htmlFor="category-description">Description</label>
          <Textarea id="category-description" rows={3} {...form.register("description")} />
        </div>
        <div className="flex gap-2 sm:col-span-2">
          <Button className="rounded-full" disabled={save.isPending} type="submit">
            {save.isPending ? <LoaderCircle className="size-4 animate-spin" /> : editing ? <Pencil className="size-4" /> : <Plus className="size-4" />}
            {editing ? "Save changes" : "Add category"}
          </Button>
          {editing && (
            <Button
              className="rounded-full"
              onClick={() => {
                setEditing(null);
                form.reset(emptyValues);
              }}
              type="button"
              variant="outline"
            >
              Cancel
            </Button>
          )}
        </div>
      </form>

      <div className="mt-5 overflow-hidden rounded-2xl border border-border">
        {categories.isPending ? (
          <div className="space-y-3 p-5">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : categories.isError ? (
          <p className="p-5 text-sm text-destructive">{categories.error.message}</p>
        ) : categories.data.length === 0 ? (
          <p className="p-8 text-center text-sm text-muted-foreground">No categories yet.</p>
        ) : (
          <ul className="divide-y divide-border">
            {categories.data.map((category) => (
              <li className="flex flex-wrap items-center justify-between gap-4 p-4" key={category.id}>
                <div className="min-w-0">
                  <p className="font-medium">{category.name}</p>
                  <p className="mt-1 truncate text-xs text-muted-foreground">
                    {category.description || "No description"}
                    {category.image_url ? " · Image configured" : ""}
                  </p>
                </div>
                <div className="flex gap-2">
                  <Button aria-label={`Edit ${category.name}`} className="size-9 rounded-full" onClick={() => edit(category)} size="icon" variant="outline">
                    <Pencil className="size-4" />
                  </Button>
                  <Button
                    aria-label={`Delete ${category.name}`}
                    className="size-9 rounded-full"
                    disabled={remove.isPending}
                    onClick={() => {
                      if (window.confirm(`Delete category “${category.name}”?`)) remove.mutate(category);
                    }}
                    size="icon"
                    variant="outline"
                  >
                    <Trash2 className="size-4" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
