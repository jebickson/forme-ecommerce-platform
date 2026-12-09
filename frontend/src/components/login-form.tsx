"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import { loginSchema, type LoginValues } from "@/lib/schemas";
import type { User } from "@/lib/types";

export function LoginForm({ admin = false }: { admin?: boolean }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [showPassword, setShowPassword] = useState(false);
  const [adminError, setAdminError] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  async function onSubmit(values: LoginValues) {
    if (admin) setAdminError("");
    try {
      const user = await apiFetch<User>(admin ? "/api/admin/login" : "/api/auth/login", {
        method: "POST",
        body: JSON.stringify(values),
      });
      if (admin) queryClient.clear();
      queryClient.setQueryData(["current-user"], user);
      toast.success(`Welcome back, ${user.first_name}.`);
      if (admin) {
        window.location.replace("/admin");
      } else {
        const next = new URLSearchParams(window.location.search).get("next");
        router.replace(next && /^(?:\/wishlist|\/products(?:\/[a-z0-9-]+)?|\/categories(?:\/[a-z0-9-]+)?|\/)$/i.test(next) ? next : "/account");
      }
    } catch (error) {
      if (error instanceof ApiError && error.message === "Authenticator or recovery code required.") setNeedsCode(true);
      if (admin) {
        setAdminError(error instanceof ApiError
          ? error.status === 403
            ? "Access denied. This JebicksonShop account does not have administrator access."
            : error.message
          : "Unable to sign in. Please try again.");
        return;
      }
      toast.error(
        error instanceof ApiError ? error.message : "We couldn’t sign you in.",
      );
    }
  }

  return (
    <form method="post" className="space-y-5" noValidate onSubmit={handleSubmit(onSubmit)}>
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
        <div className="relative">
          <Input
            autoComplete="current-password"
            className="h-12 rounded-xl bg-background pr-12"
            id="password"
            placeholder="Your password"
            type={showPassword ? "text" : "password"}
            {...register("password")}
          />
          <button
            aria-label={showPassword ? "Hide password" : "Show password"}
            className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-muted-foreground hover:text-foreground"
            onClick={() => setShowPassword((value) => !value)}
            type="button"
          >
            {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
          </button>
        </div>
        {errors.password && <p className="field-error">{errors.password.message}</p>}
        <Link className="mt-2 inline-block text-sm font-medium text-primary hover:underline" href="/forgot-password">
          Forgot password?
        </Link>
      </div>
      {needsCode && <div>
        <label className="form-label" htmlFor="otp">Authenticator or recovery code</label>
        <Input id="otp" className="h-12 rounded-xl bg-background" autoComplete="one-time-code" maxLength={64} {...register("otp")} />
      </div>}
      {adminError && <p className="field-error" role="alert">{adminError}</p>}
      <Button className="h-12 w-full rounded-xl text-sm" disabled={isSubmitting} type="submit">
        {isSubmitting ? <LoaderCircle className="size-4 animate-spin" /> : null}
        {isSubmitting ? "Signing you in…" : "Sign in"}
      </Button>
      <p className="text-center text-xs leading-5 text-muted-foreground">
        Your password is sent only to our authentication service over the local server proxy.
      </p>
    </form>
  );
}
