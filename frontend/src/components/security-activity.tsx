"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ActiveSessions } from "@/components/active-sessions";

type SecurityEvent = { id: string; kind: string; user_id: string | null; created_at: string };
type EventPage = { items: SecurityEvent[]; total: number };
type MfaStatus = { enabled: boolean };
type Setup = { secret: string; provisioning_uri: string };
const base = "/api/admin/security";
const box = "space-y-4 rounded-2xl border border-border bg-card p-5";

export function SecurityActivity() {
  const [offset, setOffset] = useState(0);
  const events = useQuery({ queryKey: ["security-events", offset], queryFn: () => apiFetch<EventPage>(`${base}/events?limit=20&offset=${offset}`) });

  return <div className="space-y-6">
    <header><p className="eyebrow">Administration</p><h1 className="font-heading text-3xl">Security activity</h1></header>
    <MfaSettings />
    <ActiveSessions />
    <section className={box} aria-label="Security events">
      <h2 className="text-lg font-medium">Authentication events</h2>
      {events.isPending && <p role="status">Loading security events…</p>}
      {events.error && <p role="alert">{events.error.message}</p>}
      {events.data && !events.data.items.length && <p>No security events recorded.</p>}
      {events.data?.items.map((entry) => <div key={entry.id} className="flex flex-wrap justify-between gap-2 border-b border-border py-2 text-sm">
        <span className="capitalize">{entry.kind.replaceAll("_", " ")}</span>
        <time dateTime={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</time>
        {entry.user_id && <span className="w-full break-all text-muted-foreground">Account {entry.user_id}</span>}
      </div>)}
      {events.data && events.data.total > 20 && <div className="flex gap-2">
        <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - 20)}>Previous</Button>
        <Button variant="outline" disabled={offset + 20 >= events.data.total} onClick={() => setOffset(offset + 20)}>Next</Button>
      </div>}
    </section>
  </div>;
}

function MfaSettings() {
  const client = useQueryClient();
  const [setup, setSetup] = useState<Setup>();
  const [codes, setCodes] = useState<string[]>([]);
  const state = useQuery({ queryKey: ["security-mfa"], queryFn: () => apiFetch<MfaStatus>(`${base}/mfa`) });
  const mutation = useMutation({
    mutationFn: async (values: { password: string; code: string }) => {
      if (setup) {
        const result = await apiFetch<{ recovery_codes: string[] }>(`${base}/mfa/confirm`, { method: "POST", body: JSON.stringify({ code: values.code }) });
        setCodes(result.recovery_codes);
        setSetup(undefined);
      } else if (state.data?.enabled) {
        await apiFetch(`${base}/mfa`, { method: "DELETE", body: JSON.stringify(values) });
        setCodes([]);
      } else {
        const result = await apiFetch<Setup>(`${base}/mfa/setup`, { method: "POST", body: JSON.stringify({ password: values.password }) });
        setSetup(result);
      }
    },
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["security-mfa"] }); },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    mutation.mutate({ password: String(form.get("password") ?? ""), code: String(form.get("code") ?? "") });
    event.currentTarget.reset();
  }
  return <section className={box} aria-label="Two-factor authentication">
    <h2 className="text-lg font-medium">Two-factor authentication</h2>
    {state.isPending && <p role="status">Checking two-factor authentication…</p>}
    {state.error && <p role="alert">{state.error.message}</p>}
    {state.data && <p className="text-sm text-muted-foreground">{state.data.enabled ? "Authenticator verification is enabled." : "Add an authenticator app to protect administrator sign-in."}</p>}
    {setup && <div className="text-sm"><p>Enter this setup key in your authenticator app, then enter its current code below.</p><code className="break-all">{setup.secret}</code></div>}
    {codes.length > 0 && <div className="text-sm"><p>Save these single-use recovery codes now. They will not be shown again.</p><ul>{codes.map((code) => <li key={code}><code>{code}</code></li>)}</ul></div>}
    {state.data && <form onSubmit={submit} className="max-w-sm space-y-3">
      {!setup && <label className="block text-sm">Current password<Input name="password" type="password" autoComplete="current-password" required /></label>}
      {(setup || state.data.enabled) && <label className="block text-sm">Authenticator code<Input name="code" autoComplete="one-time-code" maxLength={64} required /></label>}
      <Button type="submit" disabled={mutation.isPending} variant={state.data.enabled ? "outline" : "default"}>{setup ? "Confirm setup" : state.data.enabled ? "Disable two-factor authentication" : "Set up authenticator"}</Button>
    </form>}
    {mutation.error && <p role="alert">{mutation.error.message}</p>}
  </section>;
}
