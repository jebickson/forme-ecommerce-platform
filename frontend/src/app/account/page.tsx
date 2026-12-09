"use client";

import { MyReviews } from "@/components/reviews";
import { ActiveSessions } from "@/components/active-sessions";
import { RecommendationPrivacy } from "@/components/recommendation-privacy";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Headset, LoaderCircle, LogOut, ShieldCheck, UserRound } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, apiFetch, useCurrentUserQueryOptions } from "@/lib/api";
import { profileSchema, type ProfileValues } from "@/lib/schemas";
import type { User } from "@/lib/types";

export default function AccountPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const userQuery = useQuery(useCurrentUserQueryOptions());
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: { first_name: "", last_name: "" },
  });

  useEffect(() => {
    if (userQuery.data) {
      reset({
        first_name: userQuery.data.first_name,
        last_name: userQuery.data.last_name,
      });
    }
  }, [reset, userQuery.data]);

  async function saveProfile(values: ProfileValues) {
    try {
      const user = await apiFetch<User>("/api/auth/me", {
        method: "PATCH",
        body: JSON.stringify(values),
      });
      queryClient.setQueryData(["current-user"], user);
      toast.success("Your details have been updated.");
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Your details couldn’t be saved.");
    }
  }

  async function signOut() {
    try {
      await apiFetch<{ message: string }>("/api/auth/logout", { method: "POST" });
      queryClient.clear();
      toast.success("You’re signed out.");
      router.replace("/");
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "We couldn’t sign you out.");
    }
  }

  if (userQuery.isPending) {
    return (
      <div className="page-container max-w-4xl py-12">
        <Skeleton className="mb-5 h-3 w-24" />
        <Skeleton className="mb-8 h-10 w-64" />
        <Skeleton className="h-64 rounded-[24px]" />
      </div>
    );
  }

  if (userQuery.isError) {
    return (
      <div className="page-container max-w-4xl py-12">
        <EmptyState
          description={userQuery.error.message}
          error
          title="Account details unavailable"
        />
      </div>
    );
  }

  const user = userQuery.data;
  if (!user) {
    return (
      <div className="page-container max-w-4xl py-12">
        <EmptyState
          action={
            <Button
              className="rounded-full"
              nativeButton={false}
              render={<Link href="/login" />}
            >
              Sign in
            </Button>
          }
          description="Sign in to see and update your account details."
          title="Your account, when you’re ready"
        />
      </div>
    );
  }

  return (
    <div className="page-container max-w-4xl py-10 sm:py-14">
      <SectionHeading
        action={
          <Button
            className="rounded-full"
            onClick={() => void signOut()}
            variant="outline"
          >
            <LogOut className="size-4" /> Sign out
          </Button>
        }
        description="Your personal details, kept simple and up to date."
        eyebrow="Your space"
        title={`Hello, ${user.first_name}.`}
      />

      <div className="mb-5"><ActiveSessions /></div>

      <div className="grid gap-5 md:grid-cols-[0.8fr_1.2fr]">
        <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
          <div className="flex size-12 items-center justify-center rounded-2xl bg-accent text-primary">
            <UserRound className="size-5" />
          </div>
          <p className="mt-5 text-xs font-medium uppercase tracking-[0.15em] text-muted-foreground">
            Account email
          </p>
          <p className="mt-1 break-all text-sm font-medium">{user.email}</p>
          <div className="mt-5 flex items-center gap-2 border-t border-border pt-4 text-xs text-muted-foreground">
            <ShieldCheck className="size-4 text-primary" />
            {user.is_active ? "Account active" : "Account inactive"}
          </div>
        </section>

        <section className="rounded-[24px] border border-border bg-card p-5 sm:p-6">
          <h2 className="font-heading text-xl tracking-tight">Personal details</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Update the name connected to your account.
          </p>
          <form
            className="mt-5 grid gap-4 sm:grid-cols-2"
            noValidate
            onSubmit={handleSubmit(saveProfile)}
          >
            <div>
              <label className="form-label" htmlFor="first_name">First name</label>
              <Input
                autoComplete="given-name"
                className="h-11 rounded-xl"
                id="first_name"
                {...register("first_name")}
              />
              {errors.first_name && <p className="field-error">{errors.first_name.message}</p>}
            </div>
            <div>
              <label className="form-label" htmlFor="last_name">Last name</label>
              <Input
                autoComplete="family-name"
                className="h-11 rounded-xl"
                id="last_name"
                {...register("last_name")}
              />
              {errors.last_name && <p className="field-error">{errors.last_name.message}</p>}
            </div>
            <Button
              className="h-11 rounded-xl sm:col-span-2 sm:justify-self-start sm:px-7"
              disabled={isSubmitting}
              type="submit"
            >
              {isSubmitting && <LoaderCircle className="size-4 animate-spin" />}
              Save changes
            </Button>
          </form>
        </section>
      </div>
      <Link
        className="mt-5 flex items-center justify-between rounded-[22px] border border-border bg-card p-5 transition hover:border-primary/35 sm:p-6"
        href="/orders"
      >
        <span>
          <span className="block font-medium">Order history</span>
          <span className="mt-1 block text-xs text-muted-foreground">
            View order details, delivery addresses and current status.
          </span>
        </span>
        <ArrowRight className="size-4 text-muted-foreground" />
      </Link>
      <Link className="mt-3 flex items-center justify-between rounded-[22px] border border-border bg-card p-5 transition hover:border-primary/35 sm:p-6" href="/support">
        <span><span className="flex items-center gap-2 font-medium"><Headset className="size-4 text-primary" /> Customer support</span><span className="mt-1 block text-xs text-muted-foreground">View support requests and contact our team.</span></span><ArrowRight className="size-4 text-muted-foreground" />
      </Link>
      <RecommendationPrivacy />
      <MyReviews userId={user.id} />
    </div>
  );
}
