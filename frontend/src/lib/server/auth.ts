import "server-only";

import { cookies } from "next/headers";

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
  if (!token) {
    return {
      response: Response.json(
        { detail: "Sign in to continue." },
        { status: 401 },
      ),
    };
  }

  const response = await fetchBackend(`${userServiceUrl}/users/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (response.status === 503) return { response };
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
        { detail: "Product management is restricted to configured admins." },
        { status: 403 },
      ),
    };
  }

  return { user: parsed.data };
}
