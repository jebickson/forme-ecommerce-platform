"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import { registerSchema, type RegisterValues } from "@/lib/schemas";

export function RegisterForm() {
  const router = useRouter();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({ resolver: zodResolver(registerSchema) });

  async function onSubmit(values: RegisterValues) {
    const payload = {
      email: values.email,
      first_name: values.first_name,
      last_name: values.last_name,
      password: values.password,
    };
    try {
      await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast.success("Your account is ready. Sign in to continue.");
      router.replace("/login");
    } catch (error) {
      toast.error(
        error instanceof ApiError ? error.message : "We couldn’t create your account.",
      );
    }
  }

  return (
    <form method="post" className="space-y-4" noValidate onSubmit={handleSubmit(onSubmit)}>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="form-label" htmlFor="first_name">First name</label>
          <Input
            autoComplete="given-name"
            className="h-12 rounded-xl bg-background"
            id="first_name"
            placeholder="First name"
            {...register("first_name")}
          />
          {errors.first_name && <p className="field-error">{errors.first_name.message}</p>}
        </div>
        <div>
          <label className="form-label" htmlFor="last_name">Last name</label>
          <Input
            autoComplete="family-name"
            className="h-12 rounded-xl bg-background"
            id="last_name"
            placeholder="Last name"
            {...register("last_name")}
          />
          {errors.last_name && <p className="field-error">{errors.last_name.message}</p>}
        </div>
      </div>
      <div>
        <label className="form-label" htmlFor="email">Email address</label>
        <Input
          autoComplete="email"
          className="h-12 rounded-xl bg-background"
          id="email"
          placeholder="you@example.com"
          type="email"
          {...register("email")}
        />
        {errors.email && <p className="field-error">{errors.email.message}</p>}
      </div>
      <div>
        <label className="form-label" htmlFor="password">Password</label>
        <Input
          autoComplete="new-password"
          className="h-12 rounded-xl bg-background"
          id="password"
          placeholder="At least 8 characters"
          type="password"
          {...register("password")}
        />
        {errors.password && <p className="field-error">{errors.password.message}</p>}
        <p className="mt-1.5 text-[11px] text-muted-foreground">
          Include an uppercase letter and a number.
        </p>
      </div>
      <div>
        <label className="form-label" htmlFor="confirm_password">Confirm password</label>
        <Input
          autoComplete="new-password"
          className="h-12 rounded-xl bg-background"
          id="confirm_password"
          placeholder="Type your password again"
          type="password"
          {...register("confirm_password")}
        />
        {errors.confirm_password && (
          <p className="field-error">{errors.confirm_password.message}</p>
        )}
      </div>
      <Button className="h-12 w-full rounded-xl text-sm" disabled={isSubmitting} type="submit">
        {isSubmitting ? <LoaderCircle className="size-4 animate-spin" /> : null}
        {isSubmitting ? "Creating your account…" : "Create account"}
      </Button>
      <p className="text-center text-xs leading-5 text-muted-foreground">
        By continuing, you agree to use your account responsibly.
      </p>
    </form>
  );
}
