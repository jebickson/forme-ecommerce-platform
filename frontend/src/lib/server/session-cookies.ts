import "server-only";

import { cookies } from "next/headers";

export type SessionTokens = { access_token: string; refresh_token: string; token_type: "bearer"; access_expires_in?: number; refresh_expires_in?: number };

export function isSessionTokens(value: unknown): value is SessionTokens {
  if (!value || typeof value !== "object") return false;
  const data = value as Partial<SessionTokens>;
  return typeof data.access_token === "string" && typeof data.refresh_token === "string" && data.token_type === "bearer";
}

const cookieOptions = { httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax" as const, path: "/" };

export async function setSessionCookies(tokens: SessionTokens) {
  const store = await cookies();
  const age = (value: number | undefined, fallback: number) => typeof value === "number" && Number.isSafeInteger(value) && value > 0 ? Math.min(value, fallback) : fallback;
  store.set("store_access", tokens.access_token, { ...cookieOptions, maxAge: age(tokens.access_expires_in, 30 * 60) });
  store.set("store_refresh", tokens.refresh_token, { ...cookieOptions, maxAge: age(tokens.refresh_expires_in, 7 * 24 * 60 * 60) });
}

export async function clearSessionCookies() {
  const store = await cookies();
  for (const name of ["store_access", "store_refresh"]) {
    store.set(name, "", { ...cookieOptions, maxAge: 0 });
  }
}
