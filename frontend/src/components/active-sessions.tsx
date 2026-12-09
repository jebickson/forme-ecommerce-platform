"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";

type Session = { id: string; created_at: string; last_used_at: string; expires_at: string; current: boolean };

export function ActiveSessions() {
  const client = useQueryClient();
  const sessions = useQuery({ queryKey: ["account-sessions"], queryFn: () => apiFetch<{items: Session[]}>("/api/auth/sessions") });
  const revoke = useMutation({
    mutationFn: (id: string) => apiFetch(`/api/auth/sessions/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["account-sessions"] }); },
  });
  return <section className="space-y-3 rounded-2xl border border-border bg-card p-5" aria-label="Active sessions">
    <h2 className="text-lg font-medium">Active sessions</h2>
    {sessions.isPending && <p role="status">Checking your sessions…</p>}
    {sessions.error && <p role="alert">{sessions.error.message}</p>}
    {revoke.error && <p role="alert">{revoke.error.message}</p>}
    {sessions.data && !sessions.data.items.length && <p className="text-sm text-muted-foreground">No active sessions to manage. Sessions appear after you sign in again.</p>}
    {sessions.data?.items.map((session) => <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3" key={session.id}>
      <div className="text-sm"><p>{session.current ? "This session" : "Other session"}</p><p className="text-muted-foreground">Last used {new Date(session.last_used_at || session.created_at).toLocaleString()}</p></div>
      {!session.current && <Button variant="outline" disabled={revoke.isPending} onClick={() => revoke.mutate(session.id)}>Revoke session</Button>}
    </div>)}
  </section>;
}
