"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { createAddress, deleteAddress, updateAddress } from "@/lib/api";
import { shippingAddressSchema, type ShippingAddressValues } from "@/lib/schemas";
import type { ShippingAddress } from "@/lib/types";

const addressFields = [
  { name: "recipient_name", label: "Recipient name", autoComplete: "name" },
  { name: "phone", label: "Phone number", autoComplete: "tel" },
  { name: "address_line1", label: "Address line 1", autoComplete: "address-line1" },
  { name: "address_line2", label: "Address line 2 (optional)", autoComplete: "address-line2" },
  { name: "city", label: "City", autoComplete: "address-level2" },
  { name: "state", label: "State", autoComplete: "address-level1" },
  { name: "postal_code", label: "Postal code", autoComplete: "postal-code" },
  { name: "country", label: "Country", autoComplete: "country-name" },
] as const;


export function CheckoutAddresses({
  addresses,
  disabled,
  error,
  loading,
  onBusyChange,
  onRetry,
  onSelect,
  queryKey,
  selectedId,
}: {
  addresses: ShippingAddress[];
  disabled: boolean;
  error: boolean;
  loading: boolean;
  onBusyChange: (busy: boolean) => void;
  onRetry: () => void;
  onSelect: (id: string | undefined) => void;
  queryKey: readonly ["addresses", string | undefined];
  selectedId?: string;
}) {
  const queryClient = useQueryClient();
  const [editor, setEditor] = useState<ShippingAddress | "new" | null>(null);
  const [deleting, setDeleting] = useState<string>();
  const [busy, setBusy] = useState(false);
  const locked = disabled || busy;
  const showEditor = editor !== null || (!loading && !error && addresses.length === 0);
  const edited = editor && editor !== "new" ? editor : undefined;
  const { register, handleSubmit, reset, formState: { errors } } = useForm<ShippingAddressValues>({
    resolver: zodResolver(shippingAddressSchema),
    defaultValues: emptyAddress,
  });

  function openEditor(address?: ShippingAddress) {
    reset(address ? { ...address, address_line2: address.address_line2 ?? "" } : emptyAddress);
    setEditor(address ?? "new");
    onBusyChange(true);
  }

  function closeEditor() {
    setEditor(null);
    reset(emptyAddress);
    onBusyChange(false);
  }

  async function changeAddress(action: () => Promise<void>, failure: string) {
    setBusy(true);
    onBusyChange(true);
    let failed = false;
    try {
      await action();
    } catch (failureReason) {
      failed = true;
      toast.error(failureReason instanceof Error ? failureReason.message : failure);
    } finally {
      setBusy(false);
      onBusyChange(failed && editor !== null);
    }
  }

  function cacheAddress(address: ShippingAddress) {
    queryClient.setQueryData<ShippingAddress[]>(queryKey, (current = []) => [
      address,
      ...current.filter((entry) => entry.id !== address.id).map((entry) =>
        address.is_default ? { ...entry, is_default: false } : entry,
      ),
    ]);
  }

  async function save(values: ShippingAddressValues) {
    const payload = { ...values, address_line2: values.address_line2 || null };
    await changeAddress(async () => {
      const address = edited
        ? await updateAddress(edited.id, payload)
        : await createAddress(payload);
      cacheAddress(address);
      onSelect(address.id);
      closeEditor();
      await queryClient.invalidateQueries({ queryKey });
      toast.success(edited ? "Shipping address updated." : "Shipping address saved.");
    }, "Unable to save the shipping address.");
  }

  async function setDefault(id: string) {
    await changeAddress(async () => {
      cacheAddress(await updateAddress(id, { is_default: true }));
      await queryClient.invalidateQueries({ queryKey });
      toast.success("Default shipping address updated.");
    }, "Unable to set the default shipping address.");
  }

  async function remove(id: string) {
    await changeAddress(async () => {
      await deleteAddress(id);
      if (id === selectedId) onSelect(undefined);
      queryClient.setQueryData<ShippingAddress[]>(queryKey, (current = []) =>
        current.filter((entry) => entry.id !== id),
      );
      setDeleting(undefined);
      await queryClient.invalidateQueries({ queryKey });
      toast.success("Shipping address removed.");
    }, "Unable to remove the shipping address.");
  }

  return (
    <section className="rounded-[24px] border border-border bg-card p-5 sm:p-7" aria-labelledby="shipping-heading">
      <p className="eyebrow">01 Delivery</p>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-heading text-2xl tracking-tight" id="shipping-heading">Shipping address</h2>
        {!showEditor && !loading && (
          <Button type="button" variant="outline" disabled={locked} onClick={() => openEditor()}>
            Add a new address
          </Button>
        )}
      </div>

      {loading && <Skeleton className="mt-5 h-28 rounded-2xl" />}
      {error && (
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-destructive" role="status">
          <p>Saved addresses could not be loaded.</p>
          <Button type="button" variant="outline" onClick={onRetry}>Retry</Button>
        </div>
      )}

      {addresses.length > 0 && (
        <fieldset className="mt-5 grid min-w-0 gap-3 sm:grid-cols-2" disabled={locked || showEditor}>
          <legend className="sr-only">Select a shipping address</legend>
          {addresses.map((address) => (
            <div
              className={`min-w-0 rounded-2xl border transition ${selectedId === address.id
                ? "border-primary bg-primary/5 ring-2 ring-primary/15"
                : "border-border bg-background hover:border-primary/40"}`}
              key={address.id}
            >
              <label className="flex cursor-pointer items-start gap-3 p-4">
                <input
                  aria-label={`${address.recipient_name}, ${address.address_line1}`}
                  checked={selectedId === address.id}
                  className="mt-1 size-4 shrink-0 accent-primary"
                  name="shipping-address"
                  onChange={() => onSelect(address.id)}
                  type="radio"
                  value={address.id}
                />
                <span className="min-w-0 break-words">
                  <span className="block font-medium">{address.recipient_name}</span>
                  <span className="mt-1 block text-sm leading-6 text-muted-foreground">
                    {address.address_line1}{address.address_line2 ? `, ${address.address_line2}` : ""}
                    <br />
                    {address.city}, {address.state} {address.postal_code}
                    <br />
                    {address.country} / {address.phone}
                  </span>
                  <span className="mt-2 flex flex-wrap gap-x-3 text-xs font-medium text-primary">
                    {selectedId === address.id && <span>Selected for delivery</span>}
                    {address.is_default && <span>Default address</span>}
                  </span>
                </span>
              </label>
              <div className="flex flex-wrap gap-1 border-t border-border/70 px-2 py-1">
                {deleting === address.id ? (
                  <>
                    <p className="w-full px-2 py-1 text-sm">Remove this saved address?</p>
                    <Button size="sm" type="button" variant="destructive" onClick={() => void remove(address.id)}>
                      Remove address
                    </Button>
                    <Button size="sm" type="button" variant="ghost" onClick={() => setDeleting(undefined)}>
                      Cancel
                    </Button>
                  </>
                ) : (
                  <>
                    <Button size="sm" type="button" variant="ghost" onClick={() => openEditor(address)}>Edit</Button>
                    {!address.is_default && (
                      <Button size="sm" type="button" variant="ghost" onClick={() => void setDefault(address.id)}>
                        Set as default
                      </Button>
                    )}
                    <Button size="sm" type="button" variant="ghost" onClick={() => setDeleting(address.id)}>Delete</Button>
                  </>
                )}
              </div>
            </div>
          ))}
        </fieldset>
      )}

      {showEditor && (
        <form className="mt-5 space-y-4" noValidate onSubmit={handleSubmit(save)}>
          <h3 className="font-medium">{edited ? "Edit shipping address" : "New shipping address"}</h3>
          <fieldset className="grid gap-4 sm:grid-cols-2" disabled={locked}>
            <legend className="sr-only">Shipping address details</legend>
            {addressFields.map((field) => (
              <div className={field.name.startsWith("address_line") ? "sm:col-span-2" : ""} key={field.name}>
                <label className="form-label" htmlFor={field.name}>{field.label}</label>
                <Input autoComplete={field.autoComplete} className="h-11 rounded-xl bg-background"
                  id={field.name} {...register(field.name)} />
                {errors[field.name]?.message && <p className="field-error">{errors[field.name]?.message}</p>}
              </div>
            ))}
          </fieldset>
          <div className="flex flex-wrap gap-2">
            <Button disabled={locked} type="submit">Save address</Button>
            {editor !== null && (
              <Button disabled={locked} onClick={closeEditor} type="button" variant="ghost">Cancel</Button>
            )}
          </div>
        </form>
      )}
    </section>
  );
}

const emptyAddress: ShippingAddressValues = {
  recipient_name: "",
  phone: "",
  address_line1: "",
  address_line2: "",
  city: "",
  state: "",
  postal_code: "",
  country: "India",
  is_default: false,
};
