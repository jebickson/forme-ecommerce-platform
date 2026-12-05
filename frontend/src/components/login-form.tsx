"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import { loginSchema, type LoginValues } from "@/lib/schemas";
import type { User } from "@/lib/types";

export function LoginForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [showPassword, setShowPassword] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({ resolver: zodResolver(loginSchema) });

  async function onSubmit(values: LoginValues) {
    try {
      const user = await apiFetch<User>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify(values),
      });
      queryClient.setQueryData(["current-user"], user);
      toast.success(`Welcome back, ${user.first_name}.`);
      router.replace("/account");
    } catch (error) {
      toast.error(
        error instanceof ApiError ? error.message : "We couldn’t sign you in.",
      );
    }
  }

  return (
    <form className="space-y-5" noValidate onSubmit={handleSubmit(onSubmit)}>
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
      </div>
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
