"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

type Preference = { personalized_enabled: boolean };

export function RecommendationPrivacy() {
  const isClient = useIsClient();
  const queryClient = useQueryClient();
  const user = useQuery(useCurrentUserQueryOptions());
  const [saving, setSaving] = useState(false);
  const preference = useQuery({
    queryKey: ["recommendation-preference", user.data?.id],
    queryFn: () => apiFetch<Preference>("/api/recommendations/preferences"),
    enabled: isClient && Boolean(user.data?.id),
  });

  async function update(enabled: boolean) {
    setSaving(true);
    try {
      await apiFetch<Preference>("/api/recommendations/preferences", { method: "PUT", body: JSON.stringify({ personalized_enabled: enabled }) });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["recommendation-preference", user.data?.id] }),
        queryClient.invalidateQueries({ queryKey: ["recommendations"] }),
      ]);
      toast.success(enabled ? "Personalized picks are on." : "Personalized picks are off.");
    } catch {
      toast.error("We couldn’t update your recommendation settings.");
    } finally {
      setSaving(false);
    }
  }

  if (preference.isPending) return <Skeleton className="mt-5 h-32 rounded-[22px]" />;
  if (preference.isError) return null;
  return (
    <section className="mt-5 rounded-[24px] border border-border bg-card p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="font-heading text-xl tracking-tight">Product recommendations</h2>
          <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">Choose whether browsing, wishlist and completed purchase activity can shape your suggestions. Your order history remains unchanged.</p>
        </div>
        <Button className="rounded-full" disabled={saving} onClick={() => void update(!preference.data.personalized_enabled)} variant={preference.data.personalized_enabled ? "default" : "outline"}>
          {preference.data.personalized_enabled ? "Personalization on" : "Personalization off"}
        </Button>
      </div>
      <Button className="mt-4 rounded-full" disabled={saving} onClick={async () => {
        setSaving(true);
        try {
          await apiFetch<void>("/api/recommendations/history", { method: "DELETE" });
          await queryClient.invalidateQueries({ queryKey: ["recommendations", "recently-viewed"] });
          toast.success("Your browsing history has been cleared.");
        } catch { toast.error("Browsing history could not be cleared right now."); }
        finally { setSaving(false); }
      }} variant="outline">Clear browsing history</Button>
    </section>
  );
}
