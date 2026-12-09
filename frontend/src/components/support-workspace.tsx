"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, CheckCheck, CircleHelp, Headset, Paperclip, Star } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { ApiError, apiFetch, getOrders, useCurrentUserQueryOptions } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";

type Mode = "customer" | "admin";
type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "offline";
type Ticket = { id: string; reference: string; subject: string; category: string; order_id: string | null; status: string; priority: string; assigned_to: string | null; satisfaction: number | null; unread_count: number; status_history?: { from_status: string | null; to_status: string; note: string | null; created_at: string }[] };
type Message = { id: string; author_id: string; author_role: string; body: string; internal: boolean; read_at: string | null; created_at: string };
type TicketPage = { items: Ticket[]; total: number; offset: number; limit: number };
type MessagePage = { items: Message[]; has_more: boolean; next_before: string | null };
const statuses = ["Open", "In Progress", "Waiting for Customer", "Resolved", "Closed"];
const priorities = ["Low", "Medium", "High", "Urgent"];
const categories = ["order", "payment", "delivery", "return", "refund", "product", "general"];
const api = (mode: Mode, path: string) => (mode === "admin" ? "/api/admin/support/" : "/api/support/") + path;

export function SupportWorkspace({ mode }: { mode: Mode }) {
  const ticket = useSearchParams().get("ticket") ?? "";
  const initialTicket = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(ticket) ? ticket : "";
  return <SupportConversation key={initialTicket} mode={mode} initialTicket={initialTicket} />;
}

function SupportConversation({ mode, initialTicket }: { mode: Mode; initialTicket: string }) {
  const admin = mode === "admin";
  const queryClient = useQueryClient();
  const user = useQuery(useCurrentUserQueryOptions());
  const [selected, setSelected] = useState(initialTicket);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [offset, setOffset] = useState(0);
  const [subject, setSubject] = useState("");
  const [category, setCategory] = useState("general");
  const [orderId, setOrderId] = useState("");
  const [firstMessage, setFirstMessage] = useState("");
  const [draft, setDraft] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [typing, setTyping] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("offline");
  const [socketRetry, setSocketRetry] = useState(0);
  const [stars, setStars] = useState(0);
  const socket = useRef<WebSocket | null>(null);
  const createRequest = useRef<{ signature: string; id: string } | null>(null);
  const pendingMessage = useRef<{ ticketId: string; body: string; id: string } | null>(null);
  const sendsInFlight = useRef(new Set<string>());
  const scrollArea = useRef<HTMLDivElement>(null);
  const lastMessageId = useRef<string | null>(null);
  const list = useQuery({
    queryKey: ["support-tickets", mode, search, status, priority, offset],
    queryFn: ({ signal }) => apiFetch<TicketPage>(api(mode, "tickets?limit=50&offset=" + offset + (search ? "&q=" + encodeURIComponent(search) : "") + (status ? "&status=" + encodeURIComponent(status) : "") + (priority ? "&priority=" + encodeURIComponent(priority) : "")), { signal }),
    enabled: admin || Boolean(user.data),
    refetchInterval: 30000,
  });
  const active = list.data?.items.find((ticket) => ticket.id === selected);
  const linkedOrderQuery = useQuery({ queryKey: ["support-linked-order", active?.order_id], queryFn: () => apiFetch<{ items: { id: string; order_number: string; status: string; subtotal: string; discount_amount: string; payment_reference: string | null }[] }>("/api/admin/orders?q=" + encodeURIComponent(active?.order_id ?? "")), enabled: admin && Boolean(active?.order_id), retry: false });
  const linkedShipmentQuery = useQuery({ queryKey: ["support-linked-shipment", linkedOrderQuery.data?.items.find((item) => item.id === active?.order_id)?.order_number], queryFn: () => apiFetch<{ items: { order_id: string; tracking_number: string; status: string }[] }>("/api/admin/shipments?q=" + encodeURIComponent(linkedOrderQuery.data?.items.find((item) => item.id === active?.order_id)?.order_number ?? "")), enabled: admin && Boolean(linkedOrderQuery.data?.items.some((item) => item.id === active?.order_id)), retry: false });
  const linkedOrder = linkedOrderQuery.data?.items.find((item) => item.id === active?.order_id);
  const linkedShipment = linkedShipmentQuery.data?.items.find((item) => item.order_id === active?.order_id);
  const detail = useQuery({ queryKey: ["support-ticket", mode, selected], queryFn: ({ signal }) => apiFetch<Ticket>(api(mode, "tickets/" + selected), { signal }), enabled: Boolean(selected), refetchInterval: selected && connectionStatus !== "connected" ? 10000 : false });
  const messages = useQuery({ queryKey: ["support-messages", mode, selected], queryFn: ({ signal }) => apiFetch<MessagePage>(api(mode, "tickets/" + selected + "/messages?limit=100"), { signal }), enabled: Boolean(selected), refetchInterval: selected ? (connectionStatus === "connected" ? 15000 : 5000) : false });
  const orders = useQuery({ queryKey: ["support-order-picker", user.data?.id], queryFn: getOrders, enabled: !admin && Boolean(user.data), retry: false });
  const faqs = useQuery({ queryKey: ["support-faq"], queryFn: () => apiFetch<{ items: { question: string; answer: string }[] }>("/api/support/faqs"), enabled: !admin });
  const metrics = useQuery({ queryKey: ["support-metrics"], queryFn: () => apiFetch<{ total_tickets: number; active_tickets: number; average_satisfaction: number | null; average_response_seconds: number | null }>("/api/admin/support/metrics"), enabled: admin });
  const agents = useQuery({ queryKey: ["support-agents"], queryFn: () => apiFetch<{ items: string[] }>("/api/admin/support/agents"), enabled: admin });
  const audit = useQuery({ queryKey: ["support-audit", selected], queryFn: () => apiFetch<{ items: { id: string; actor_id: string; action: string; created_at: string }[] }>("/api/admin/support/tickets/" + selected + "/audit"), enabled: admin && Boolean(selected) });
  const attachmentList = useQuery({ queryKey: ["support-attachments", selected], queryFn: () => apiFetch<{ items: { id: string; filename: string; size: number }[] }>(api(mode, "tickets/" + selected + "/attachments")), enabled: Boolean(selected) });
  const create = useMutation({ mutationFn: async () => {
    const payload = { category, subject: subject.trim(), message: firstMessage.trim(), order_id: orderId || null };
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(payload)));
    const signature = Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join("");
    if (createRequest.current?.signature !== signature) {
      let saved: { signature?: string; id?: string } | null = null;
      try { saved = JSON.parse(sessionStorage.getItem("support-ticket-request-id") ?? "null") as { signature?: string; id?: string } | null; } catch { saved = null; }
      createRequest.current = saved?.signature === signature && saved.id ? { signature, id: saved.id } : { signature, id: crypto.randomUUID() };
      sessionStorage.setItem("support-ticket-request-id", JSON.stringify(createRequest.current));
    }
    return apiFetch<Ticket>("/api/support/tickets", { method: "POST", body: JSON.stringify({ ...payload, client_request_id: createRequest.current.id }) });
  }, onSuccess: async (ticket) => { createRequest.current = null; sessionStorage.removeItem("support-ticket-request-id"); setSelected(ticket.id); setDraft(""); setFile(null); setTyping(false); setStars(0); pendingMessage.current = null; lastMessageId.current = null; setSubject(""); setFirstMessage(""); setOrderId(""); await queryClient.invalidateQueries({ queryKey: ["support-tickets"] }); toast.success("Support request " + ticket.reference + " created."); }, onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not create the request. Retry to safely continue.") });
  type SendInput = { ticketId: string; body: string; originalDraft: string; file: File | null; clientMessageId: string };
  const send = useMutation({ mutationFn: async ({ ticketId, body, file: attachment, clientMessageId }: SendInput) => {
    const message = await apiFetch<Message>(api(mode, "tickets/" + ticketId + "/messages"), { method: "POST", body: JSON.stringify({ client_message_id: clientMessageId, body }) });
    if (attachment && !admin) { const data = new FormData(); data.set("message_id", message.id); data.set("file", attachment); const result = await fetch("/api/support/tickets/" + ticketId + "/attachments", { method: "POST", body: data }); if (!result.ok) { const response = await result.json().catch(() => null); throw new ApiError(typeof response?.detail === "string" ? response.detail : "Your message was saved, but the attachment did not upload. Retry to attach it.", result.status); } }
    return message;
  }, onSuccess: (_message, variables) => {
    if (pendingMessage.current?.id === variables.clientMessageId) {
      pendingMessage.current = null;
      setDraft((current) => current === variables.originalDraft ? "" : current);
      setFile((current) => current === variables.file ? null : current);
    }
    void queryClient.invalidateQueries({ queryKey: ["support-messages", mode, variables.ticketId] });
    void queryClient.invalidateQueries({ queryKey: ["support-ticket", mode, variables.ticketId] });
    void queryClient.invalidateQueries({ queryKey: ["support-tickets"] });
  }, onSettled: (_data, _error, variables) => { sendsInFlight.current.delete(variables.ticketId); } });
  const patch = useMutation({ mutationFn: (body: Record<string, unknown>) => apiFetch(api(mode, "tickets/" + selected), { method: "PATCH", body: JSON.stringify(body) }), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["support-ticket", mode, selected] }); await queryClient.invalidateQueries({ queryKey: ["support-tickets"] }); await queryClient.invalidateQueries({ queryKey: ["support-metrics"] }); }, onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the request.") });
  const rate = useMutation({ mutationFn: () => apiFetch(api(mode, "tickets/" + selected + "/rating"), { method: "POST", body: JSON.stringify({ rating: stars }) }), onSuccess: () => { toast.success("Thanks for your feedback."); void queryClient.invalidateQueries({ queryKey: ["support-ticket", mode, selected] }); } });

  const submitMessage = () => {
    const body = draft.trim();
    if (!selected || !body || sendsInFlight.current.has(selected)) return;
    if (pendingMessage.current?.ticketId !== selected || pendingMessage.current.body !== body) {
      pendingMessage.current = { ticketId: selected, body, id: crypto.randomUUID() };
    }
    sendsInFlight.current.add(selected);
    send.mutate({ ticketId: selected, body, originalDraft: draft, file, clientMessageId: pendingMessage.current.id });
  };

  useEffect(() => {
    if (!selected || (!admin && !user.data?.id)) return;
    let disposed = false;
    let attempts = 0;
    let reconnectTimer: number | undefined;
    let stableTimer: number | undefined;
    let activeSocket: WebSocket | null = null;
    const maxAttempts = 7;
    const socketBase = process.env.NEXT_PUBLIC_SUPPORT_WS_URL || (location.protocol === "https:"
      ? `wss://${location.host}` : `ws://${location.hostname}:8008`);
    const invalidateConversation = () => {
      void queryClient.invalidateQueries({ queryKey: ["support-messages", mode, selected] });
      void queryClient.invalidateQueries({ queryKey: ["support-ticket", mode, selected] });
      void queryClient.invalidateQueries({ queryKey: ["support-tickets"] });
    };
    const connect = () => {
      if (disposed) return;
      setConnectionStatus(attempts === 0 ? "connecting" : "reconnecting");
      try {
        activeSocket = new WebSocket(`${socketBase.replace(/\/$/, "")}/ws/support/tickets/${selected}`);
        socket.current = activeSocket;
      } catch {
        scheduleReconnect();
        return;
      }
      activeSocket.onopen = () => {
        if (disposed || activeSocket !== socket.current) return;
        setConnectionStatus("connected");
        if (stableTimer) window.clearTimeout(stableTimer);
        stableTimer = window.setTimeout(() => { attempts = 0; }, 30000);
        activeSocket?.send(JSON.stringify({ type: "read" }));
        // Revalidate history on every connection to recover any events missed offline.
        invalidateConversation();
      };
      activeSocket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as { type?: string; user_id?: string; active?: boolean; ticket_id?: string; ticket?: { id?: string }; message?: { ticket_id?: string } };
          const eventTicketId = data.ticket_id ?? data.ticket?.id ?? data.message?.ticket_id;
          if (eventTicketId && eventTicketId !== selected) return;
          if (data.type === "typing" && data.user_id !== user.data?.id) setTyping(Boolean(data.active));
          else if (["message", "read", "ticket.updated", "ticket.created"].includes(data.type ?? "")) invalidateConversation();
        } catch { /* Ignore malformed peer events; HTTP history remains authoritative. */ }
      };
      activeSocket.onclose = () => {
        if (disposed || activeSocket !== socket.current) return;
        if (stableTimer) window.clearTimeout(stableTimer);
        socket.current = null;
        scheduleReconnect();
      };
      activeSocket.onerror = () => activeSocket?.close();
    };
    function scheduleReconnect() {
      if (disposed) return;
      if (attempts >= maxAttempts) { setConnectionStatus("offline"); socket.current = null; return; }
      setConnectionStatus("reconnecting");
      const delay = Math.min(500 * 2 ** attempts, 15000);
      attempts += 1;
      reconnectTimer = window.setTimeout(connect, delay);
    }
    connect();
    return () => {
      disposed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (stableTimer) window.clearTimeout(stableTimer);
      const oldSocket = activeSocket;
      if (socket.current === oldSocket) socket.current = null;
      if (oldSocket && oldSocket.readyState < WebSocket.CLOSING) oldSocket.close(1000, "Conversation changed");
    };
  }, [admin, mode, queryClient, selected, socketRetry, user.data?.id]);

  useEffect(() => {
    const currentLastId = messages.data?.items.at(-1)?.id ?? null;
    if (!currentLastId) { lastMessageId.current = null; return; }
    if (!lastMessageId.current || lastMessageId.current !== currentLastId) scrollArea.current?.scrollTo({ top: scrollArea.current.scrollHeight, behavior: "smooth" });
    lastMessageId.current = currentLastId;
  }, [messages.data?.items]);

  if (!admin && user.isPending) return <div className="page-container py-12"><Skeleton className="h-12 w-64" /><Skeleton className="mt-6 h-96 rounded-3xl" /></div>;
  if (!admin && !user.data) return <div className="page-container max-w-2xl py-16"><CircleHelp className="size-8 text-primary" /><h1 className="mt-5 font-heading text-4xl">We’re here to help.</h1><p className="mt-3 text-sm text-muted-foreground">Sign in to create a private support request or view past conversations.</p><Button className="mt-6 rounded-full" nativeButton={false} render={<Link href={"/login?next=" + encodeURIComponent("/support")} />}>Sign in</Button></div>;
  const unread = list.data?.items.reduce((n, ticket) => n + ticket.unread_count, 0) ?? 0;
  return <div className={admin ? "grid gap-4" : "page-container max-w-7xl py-8 sm:py-12"}>
    {!admin && <header className="mb-6"><p className="eyebrow mb-2">Personal support</p><h1 className="font-heading text-4xl tracking-tight sm:text-5xl">How can we help?</h1><p className="mt-3 text-sm text-muted-foreground">Your account keeps every conversation and reply in one place.</p></header>}
    {admin && metrics.data && <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">{[["Total tickets", metrics.data.total_tickets], ["Active", metrics.data.active_tickets], ["Average reply", metrics.data.average_response_seconds === null ? "—" : Math.round(metrics.data.average_response_seconds / 60) + " min"], ["Satisfaction", metrics.data.average_satisfaction ?? "—"]].map(([name, value]) => <div className="rounded-2xl border border-border bg-background p-4" key={name}><p className="eyebrow">{name}</p><p className="mt-2 font-heading text-2xl">{value}</p></div>)}</div>}
    {!admin && <section className="mb-5 grid gap-3 rounded-2xl border border-border bg-card p-4 sm:grid-cols-3"><div><label className="form-label" htmlFor="support-category">Topic</label><select className="h-11 w-full rounded-xl border border-input bg-background px-3 text-sm" id="support-category" value={category} onChange={(e) => setCategory(e.target.value)}>{categories.map((item) => <option key={item} value={item}>{item}</option>)}</select></div><div className="sm:col-span-2"><label className="form-label" htmlFor="support-subject">Subject</label><Input className="h-11 rounded-xl" id="support-subject" value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={160} placeholder="A short summary" /></div><div className="sm:col-span-3"><label className="form-label" htmlFor="support-order">Link an order (optional)</label><select className="h-11 w-full rounded-xl border border-input bg-background px-3 text-sm" id="support-order" value={orderId} onChange={(e) => setOrderId(e.target.value)}><option value="">No linked order</option>{orders.data?.items.map((order) => <option key={order.id} value={order.id}>{order.order_number} · {order.status}</option>)}</select></div><div className="sm:col-span-3"><label className="form-label" htmlFor="support-message">How can we help?</label><Textarea className="min-h-24 rounded-xl" id="support-message" value={firstMessage} onChange={(e) => setFirstMessage(e.target.value)} maxLength={5000} placeholder="Tell us about the issue..." /></div><Button className="rounded-xl sm:col-span-3 sm:justify-self-end" disabled={create.isPending || subject.trim().length < 4 || !firstMessage.trim()} onClick={() => create.mutate()}>Create request</Button></section>}
    {!admin && faqs.data && <details className="mb-5 rounded-2xl border border-border bg-card px-4 py-3"><summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-medium"><CircleHelp className="size-4 text-primary" /> Frequently asked questions</summary><div className="mt-3 grid gap-3 sm:grid-cols-3">{faqs.data.items.map((item) => <div className="rounded-xl bg-background p-3" key={item.question}><p className="text-sm font-medium">{item.question}</p><p className="mt-1 text-xs leading-5 text-muted-foreground">{item.answer}</p></div>)}</div></details>}
    {admin && <div className="grid gap-3 sm:grid-cols-3"><Input className="h-10 rounded-xl" aria-label="Search support tickets" placeholder="Search reference or subject" value={search} onChange={(e) => setSearch(e.target.value)} /><select className="h-10 rounded-xl border border-input bg-background px-3 text-sm" aria-label="Filter status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{statuses.map((item) => <option key={item}>{item}</option>)}</select><select className="h-10 rounded-xl border border-input bg-background px-3 text-sm" aria-label="Filter priority" value={priority} onChange={(e) => setPriority(e.target.value)}><option value="">All priorities</option>{priorities.map((item) => <option key={item}>{item}</option>)}</select></div>}
    {admin && list.data && <div className="flex items-center justify-end gap-3 text-xs text-muted-foreground"><span>Showing {list.data.total === 0 ? 0 : offset + 1}–{Math.min(offset + list.data.items.length, list.data.total)} of {list.data.total}</span><Button className="h-8 rounded-lg" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))} variant="outline">Previous</Button><Button className="h-8 rounded-lg" disabled={offset + 50 >= list.data.total} onClick={() => setOffset(offset + 50)} variant="outline">Next</Button></div>}
    <div className={"grid min-h-[520px] gap-4 " + (admin ? "lg:grid-cols-[minmax(240px,0.7fr)_minmax(0,1.7fr)]" : "lg:grid-cols-[minmax(250px,0.7fr)_minmax(0,1.7fr)]")}>
      <section className="overflow-hidden rounded-2xl border border-border bg-card" aria-label="Support requests"><div className="flex items-center justify-between border-b border-border px-4 py-3"><h2 className="font-medium">{admin ? "Unified inbox" : "Your requests"}</h2>{unread > 0 && !admin && <span className="rounded-full bg-primary px-2 py-0.5 text-xs text-primary-foreground">{unread} new</span>}</div>{list.isPending ? <div className="grid gap-2 p-4"><Skeleton className="h-16 rounded-xl" /><Skeleton className="h-16 rounded-xl" /></div> : list.isError ? <div className="p-4 text-sm text-muted-foreground">Support is temporarily unavailable. <button className="underline" onClick={() => void list.refetch()}>Retry</button></div> : !list.data.items.length ? <p className="p-5 text-sm text-muted-foreground">{admin ? "No tickets match these filters." : "Your conversations will appear here."}</p> : <div className="max-h-[620px] overflow-y-auto p-2">{list.data.items.map((ticket) => <button aria-pressed={selected === ticket.id} className={"mb-1 w-full rounded-xl p-3 text-left " + (selected === ticket.id ? "bg-accent" : "hover:bg-muted")} key={ticket.id} onClick={() => { setSelected(ticket.id); setDraft(""); setFile(null); setTyping(false); setStars(0); pendingMessage.current = null; send.reset(); lastMessageId.current = null; }}><span className="flex justify-between gap-2 text-sm font-medium"><span className="truncate">{ticket.subject}</span>{ticket.unread_count > 0 && <span className="rounded-full bg-primary px-1.5 text-[10px] text-primary-foreground">{ticket.unread_count}</span>}</span><span className="mt-1 flex justify-between gap-2 text-[11px] text-muted-foreground"><span>{ticket.reference} · {ticket.category}</span><span>{ticket.status}</span></span></button>)}</div>}</section>
      <section className="flex min-h-[520px] flex-col overflow-hidden rounded-2xl border border-border bg-card" aria-label="Conversation">
        {!selected ? <div className="m-auto p-6 text-center"><Headset className="mx-auto size-9 text-primary" /><p className="mt-3 font-medium">{admin ? "Select a conversation" : "Start with a support request"}</p><p className="mt-1 text-sm text-muted-foreground">{admin ? "Choose a request from the inbox." : "Submit the form above and our team will reply here."}</p></div> : <>
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4"><div><p className="eyebrow">{detail.data?.reference ?? active?.reference}</p><h2 className="mt-1 font-medium">{active?.subject}</h2><p className="mt-1 text-xs text-muted-foreground">{detail.data?.status ?? active?.status}{active?.order_id ? " · Order " + active.order_id : ""} <span aria-live="polite" className="ml-2">· {connectionStatus === "connected" ? "Connected" : connectionStatus === "connecting" ? "Connecting" : connectionStatus === "reconnecting" ? "Reconnecting" : "Offline"}</span>{connectionStatus === "offline" && <button className="ml-2 underline" onClick={() => setSocketRetry((value) => value + 1)}>Reconnect</button>}</p></div>{admin && <div className="flex flex-wrap gap-2"><select aria-label="Ticket status" className="h-9 rounded-lg border border-input bg-background px-2 text-xs" value={detail.data?.status ?? active?.status} onChange={(e) => patch.mutate({ status: e.target.value })}>{statuses.map((item) => <option key={item}>{item}</option>)}</select><select aria-label="Ticket priority" className="h-9 rounded-lg border border-input bg-background px-2 text-xs" value={detail.data?.priority ?? active?.priority} onChange={(e) => patch.mutate({ priority: e.target.value })}>{priorities.map((item) => <option key={item}>{item}</option>)}</select><select aria-label="Assign support agent" className="h-9 max-w-52 rounded-lg border border-input bg-background px-2 text-xs" value={detail.data?.assigned_to ?? ""} onChange={(e) => patch.mutate({ assigned_to: e.target.value || null })}><option value="">Unassigned</option>{agents.data?.items.map((id) => <option key={id} value={id}>{id}</option>)}</select></div>}</header>
          {admin && active?.order_id && <div className="border-b border-border bg-background/70 px-4 py-2 text-xs text-muted-foreground">{linkedOrderQuery.isPending ? "Loading linked order…" : linkedOrder ? <span>{linkedOrder.order_number} · Order {linkedOrder.status} · ₹{linkedOrder.subtotal} · Payment {linkedOrder.payment_reference ?? "not captured"}{linkedShipment ? " · Shipment " + linkedShipment.status + " · " + linkedShipment.tracking_number : ""}</span> : "Linked order " + active.order_id + (linkedOrderQuery.isError ? " · Details unavailable to this support role." : "")}</div>}
          {detail.data?.status_history?.length ? <div className="border-b border-border px-4 py-3"><p className="eyebrow mb-2">Status history</p><ol className="flex flex-wrap gap-x-5 gap-y-2">{detail.data.status_history.map((event, index) => <li className="min-w-32 text-xs" key={event.created_at + index}><span className="font-medium">{event.to_status}</span><span className="ml-2 text-muted-foreground">{new Date(event.created_at).toLocaleString()}</span>{event.note && <p className="mt-1 max-w-64 text-muted-foreground">{event.note}</p>}</li>)}</ol></div> : null}
          <div ref={scrollArea} className="flex-1 space-y-3 overflow-y-auto bg-background/40 p-4">{messages.isPending && <Skeleton className="h-16 w-3/4 rounded-xl" />}{messages.isError && <p className="text-sm text-muted-foreground">Messages are unavailable. <button className="underline" onClick={() => void messages.refetch()}>Retry</button></p>}{messages.data?.items.map((item) => <SupportMessage key={item.id} item={item} admin={admin} viewerId={user.data?.id} />)}{attachmentList.data?.items.map((item) => <a className="block w-fit rounded-lg border border-border bg-card px-3 py-2 text-xs underline" href={"/api/support/attachments/" + item.id} key={item.id}>{item.filename} · {Math.round(item.size / 1024)} KB</a>)}{typing && <p className="text-xs italic text-muted-foreground">The other person is typing…</p>}</div>
          {admin && <details className="border-t border-border px-4 py-2 text-xs"><summary className="cursor-pointer font-medium">Audit history · {audit.data?.items.length ?? 0}</summary><div className="mt-2 grid gap-2">{audit.data?.items.map((item) => <p className="text-muted-foreground" key={item.id}>{item.action} · {item.actor_id} · {new Date(item.created_at).toLocaleString()}</p>)}</div></details>}
          {detail.data?.status === "Resolved" && !admin && !detail.data.satisfaction && <div className="flex items-center gap-2 border-t border-border px-4 py-3"><span className="text-xs">Rate your experience</span>{[1, 2, 3, 4, 5].map((n) => <button aria-label={"Rate " + n + " stars"} key={n} onClick={() => setStars(n)} className={stars >= n ? "text-primary" : "text-muted-foreground"}><Star className="size-4 fill-current" /></button>)}<Button size="sm" disabled={!stars} onClick={() => rate.mutate()}>Submit</Button></div>}
          {messages.data?.has_more && <button className="border-t border-border py-2 text-xs text-primary underline" onClick={() => { const before = messages.data?.next_before; if (!before) return; void apiFetch<MessagePage>(api(mode, "tickets/" + selected + "/messages?limit=100&before=" + encodeURIComponent(before))).then((older) => queryClient.setQueryData<MessagePage>(["support-messages", mode, selected], (current) => current ? { ...older, items: [...older.items, ...current.items] } : older)); }}>Load earlier messages</button>}
          <form className="border-t border-border p-3" onSubmit={(e) => { e.preventDefault(); submitMessage(); }}><div className="flex items-end gap-2"><div className="min-w-0 flex-1"><Textarea aria-label="Write a reply" onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submitMessage(); } }} className="min-h-11 max-h-32 rounded-xl" maxLength={5000} value={draft} onChange={(e) => { setDraft(e.target.value); if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify({ type: "typing", active: Boolean(e.target.value) })); }} placeholder={admin ? "Reply to customer…" : "Message support…"} />{file && <p className="mt-1 text-xs">{file.name} <button className="underline" type="button" onClick={() => setFile(null)}>Remove</button></p>}</div>{!admin && <label className="flex size-11 cursor-pointer items-center justify-center rounded-xl border border-border" title="Attach image, PDF, or text"><Paperclip className="size-4" /><input className="sr-only" type="file" accept="image/jpeg,image/png,image/webp,application/pdf,text/plain" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>}<Button type="submit" className="size-11 rounded-xl" size="icon" aria-label="Send reply" disabled={!draft.trim() || send.isPending}><ArrowUp className="size-5" /></Button></div>{send.isPending && send.variables?.ticketId === selected && <p className="mt-2 text-xs text-muted-foreground">Sending…</p>}{send.isSuccess && send.variables?.ticketId === selected && <p role="status" className="mt-2 text-xs text-muted-foreground">Sent</p>}{send.isError && send.variables?.ticketId === selected && <div className="mt-2 flex items-center justify-between gap-3 text-xs text-destructive"><span role="alert">{send.error instanceof ApiError ? send.error.message : "Message was not confirmed. Your text is kept for retry."}</span><Button type="button" size="sm" variant="outline" disabled={send.isPending} onClick={submitMessage}>Retry</Button></div>}{admin && <Button className="mt-2 h-8 rounded-lg" type="button" variant="outline" disabled={!draft.trim() || patch.isPending} onClick={() => patch.mutate({ note: draft })}>Add internal note</Button>}</form>
        </>}
      </section>
    </div>
    {!admin && <p className="mt-4 text-center text-xs text-muted-foreground">Support is offline? Leave a request and our team will follow up by email.</p>}
  </div>;
}

function SupportMessage({ item, admin, viewerId }: { item: Message; admin: boolean; viewerId?: string }) {
  const ownMessage = Boolean(viewerId && item.author_id === viewerId);
  const outgoing = admin ? item.author_role === "admin" : item.author_role === "customer";
  const sender = item.internal ? "Internal note" : admin ? (item.author_role === "customer" ? "Customer" : ownMessage ? "You" : "Support Team") : (item.author_role === "customer" ? "You" : "Support Team");
  return <article aria-label={`${sender} message`} className={"max-w-[88%] rounded-2xl px-3.5 py-3 text-sm leading-6 " + (item.internal ? "mx-auto border border-dashed border-amber-500/40 bg-amber-500/10" : outgoing ? "ml-auto bg-primary text-primary-foreground" : "bg-card shadow-sm")}>
    <p className="mb-1 text-[10px] uppercase opacity-65">{sender} · {new Date(item.created_at).toLocaleString()}</p>
    <p className="whitespace-pre-wrap break-words">{item.body}</p>
    {ownMessage && <span className="mt-1 flex items-center justify-end gap-1 text-[10px] opacity-70">{item.read_at ? "Read" : "Sent"}{item.read_at && <CheckCheck aria-label="Read" className="size-3.5" />}</span>}
  </article>;
}

export function SupportLauncher() {
  const user = useQuery(useCurrentUserQueryOptions());
  const tickets = useQuery({ queryKey: ["support-tickets", "launcher", user.data?.id], queryFn: () => apiFetch<TicketPage>("/api/support/tickets?limit=50"), enabled: Boolean(user.data), staleTime: 60000 });
  if (!user.data) return null;
  const unread = tickets.data?.items.reduce((total, ticket) => total + ticket.unread_count, 0) ?? 0;
  return <Link href="/support" aria-label={"Customer support" + (unread ? ", " + unread + " unread" : "")} className="fixed bottom-5 right-5 z-40 flex h-12 items-center gap-2 rounded-full bg-primary px-4 text-sm font-medium text-primary-foreground shadow-lg transition hover:-translate-y-0.5 focus-visible:ring-4 focus-visible:ring-primary/30"><Headset className="size-4" /> Help{unread > 0 && <span className="flex size-5 items-center justify-center rounded-full bg-background text-[10px] text-foreground">{unread > 9 ? "9+" : unread}</span>}</Link>;
}
