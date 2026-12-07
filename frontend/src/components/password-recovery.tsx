"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { useIsClient } from "@/lib/use-is-client";

export function ForgotPasswordForm() {
  const hydrated = useIsClient();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const email = new FormData(event.currentTarget).get("email");
    setError("");
    setBusy(true);
    try {
      const result = await apiFetch<{ message: string }>("/api/auth/password-reset/request", {
        method: "POST", body: JSON.stringify({ email }),
      });
      setMessage(result.message);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not submit the request. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (message) {
    return <p className="rounded-xl bg-primary/10 p-4 text-sm leading-6" role="status">{message}</p>;
  }
  return (
    <form className="space-y-5" method="post" onSubmit={submit}>
      <div>
        <label className="form-label" htmlFor="recovery-email">Email address</label>
        <Input autoComplete="email" className="h-12 rounded-xl bg-background" id="recovery-email"
          name="email" placeholder="you@example.com" disabled={!hydrated || busy} required type="email" />
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
      <Button disabled={!hydrated || busy} className="h-12 w-full rounded-xl" type="submit">
        {busy && <LoaderCircle aria-hidden="true" className="animate-spin" />}
        Send reset link
      </Button>
    </form>
  );
}

function PasswordInput({ name, label }: { name: string; label: string }) {
  const [visible, setVisible] = useState(false);
  return (
    <div>
      <label className="form-label" htmlFor={name}>{label}</label>
      <div className="relative">
        <Input autoComplete="new-password" className="h-12 rounded-xl bg-background pr-12"
          id={name} name={name} minLength={8} maxLength={64} required
          type={visible ? "text" : "password"} />
        <button
          aria-label={`${visible ? "Hide" : "Show"} ${label.toLowerCase()}`}
          className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-muted-foreground hover:text-foreground focus-visible:outline-ring"
          onClick={() => setVisible(!visible)}
          type="button"
        >
          {visible ? <EyeOff aria-hidden="true" className="size-4" /> : <Eye aria-hidden="true" className="size-4" />}
        </button>
      </div>
    </div>
  );
}

function readResetToken() {
  if (typeof window === "undefined") return null;
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  return token && /^[a-f0-9]{64}$/.test(token) ? token : null;
}

export function ResetPasswordForm() {
  const hydrated = useIsClient();
  const [token, setToken] = useState(readResetToken);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const queryClient = useQueryClient();

  useEffect(() => {
    function removeFragment() {
      if (window.location.hash) {
        window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
      }
    }

    function handleHashChange() {
      setToken(readResetToken());
      removeFragment();
    }

    removeFragment();
    window.addEventListener("hashchange", handleHashChange);
    return () => window.removeEventListener("hashchange", handleHashChange);
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || busy) return;
    const data = new FormData(event.currentTarget);
    const password = String(data.get("new-password") ?? "");
    const confirmation = String(data.get("confirm-password") ?? "");
    if (password !== confirmation) {
      setError("Passwords do not match.");
      return;
    }
    if (!/\p{Lu}/u.test(password) || !/\p{Nd}/u.test(password) || new TextEncoder().encode(password).length > 72) {
      setError("Use an uppercase letter and a number. If your password contains many special characters, make it shorter.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await apiFetch("/api/auth/password-reset/confirm", {
        method: "POST",
        body: JSON.stringify({ token, password, confirm_password: confirmation }),
      });
      queryClient.clear();
      toast.success("Password reset. Sign in with your new password.");
      router.replace("/login");
      router.refresh();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not reset the password. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (!hydrated) return <p role="status" className="text-sm text-muted-foreground">Opening your reset link...</p>;
  if (!token) return (
    <div className="space-y-3 text-sm">
      <p role="alert">This reset link is missing or invalid.</p>
      <Link className="font-medium text-primary underline" href="/forgot-password">Request a new link</Link>
    </div>
  );

  return (
    <form className="space-y-5" method="post" onSubmit={submit}>
      <PasswordInput name="new-password" label="New password" />
      <PasswordInput name="confirm-password" label="Confirm password" />
      <p className="text-xs text-muted-foreground">Use at least eight characters, an uppercase letter and a number.</p>
      {error && <p className="field-error" role="alert">{error}</p>}
      <Button disabled={busy} className="h-12 w-full rounded-xl" type="submit">
        {busy && <LoaderCircle aria-hidden="true" className="animate-spin" />}
        Reset password
      </Button>
    </form>
  );
}
