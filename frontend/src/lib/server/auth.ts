import "server-only";

import { cookies } from "next/headers";
import { connection } from "next/server";

import { fetchBackend, userServiceUrl } from "@/lib/server/backend";
import { userSchema } from "@/lib/server/user-schema";
import type { User } from "@/lib/types";

export type AdminAuthorization =
  | { user: User }
  | { response: Response };

export async function getAccessToken(): Promise<string | undefined> {
  return (await cookies()).get("store_access")?.value;
}

export async function authenticatedBackendRequest(
  url: string,
  init: RequestInit = {},
): Promise<Response> {
  const token = await getAccessToken();
  if (!token) {
    return Response.json(
      { detail: "Sign in to continue." },
      { status: 401 },
    );
  }
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  return fetchBackend(url, {
    ...init,
    headers,
  });
}

export async function authorizeAdmin(): Promise<AdminAuthorization> {
  const token = await getAccessToken();
  if (token) await connection();
  return authorizeAdminToken(token);
}

export async function authorizeSupportAgent(): Promise<AdminAuthorization> {
  const token = await getAccessToken();
  if (!token) return { response: Response.json({ detail: "Sign in to continue." }, { status: 401 }) };
  await connection();
  const response = await fetchBackend(`${userServiceUrl}/users/me`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) return { response: Response.json({ detail: response.status === 503 ? "Support access is temporarily unavailable." : "Sign in to continue." }, { status: response.status === 503 ? 503 : 401 }) };
  const parsed = userSchema.safeParse(await response.json().catch(() => null));
  if (!parsed.success || !parsed.data.is_active) return { response: Response.json({ detail: "Your account cannot access support." }, { status: 403 }) };
  const permitted = new Set([process.env.ADMIN_USER_IDS, process.env.SUPPORT_AGENT_USER_IDS].filter(Boolean).join(",").split(",").map((id) => id.trim().toLowerCase()).filter(Boolean));
  if (!permitted.has(parsed.data.id.toLowerCase())) return { response: Response.json({ detail: "Support agent access is restricted to configured accounts." }, { status: 403 }) };
  return { user: parsed.data };
}

export async function authorizeAdminToken(token?: string): Promise<AdminAuthorization> {
  if (!token) {
    return {
      response: Response.json(
        { detail: "Sign in to continue." },
        { status: 401 },
      ),
    };
  }

  const response = await fetchBackend(`${userServiceUrl}/admin/users/session`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (response.status === 503 || response.status === 403) return { response };
  if (!response.ok) {
    return {
      response: Response.json(
        { detail: "Your session is no longer valid. Sign in again." },
        { status: 401 },
      ),
    };
  }

  const parsed = userSchema.safeParse(await response.json().catch(() => null));
  if (!parsed.success || !parsed.data.is_active) {
    return {
      response: Response.json(
        { detail: "Your account cannot access this page." },
        { status: 403 },
      ),
    };
  }

  const allowedIds = new Set(
    (process.env.ADMIN_USER_IDS ?? "")
      .split(",")
      .map((id) => id.trim().toLowerCase())
      .filter(Boolean),
  );
  if (!allowedIds.has(parsed.data.id.toLowerCase())) {
    return {
      response: Response.json(
        { detail: "Admin access is restricted to configured accounts." },
        { status: 403 },
      ),
    };
  }

  return { user: parsed.data };
}
