import "server-only";

import { cookies } from "next/headers";

import { authorizeAdminToken } from "@/lib/server/auth";
import { loginSchema } from "@/lib/schemas";
import {
  fetchBackend,
  relayBackendResponse,
  userServiceUrl,
} from "@/lib/server/backend";
import { userSchema } from "@/lib/server/user-schema";

const accessCookie = "store_access";
const refreshCookie = "store_refresh";

export async function signIn(request: Request, requireAdmin = false): Promise<Response> {
  const payload = await request.json().catch(() => null);
  const parsed = loginSchema.safeParse(payload);
  if (!parsed.success) {
    return Response.json(
      { detail: "Enter a valid email address and password." },
      { status: 422 },
    );
  }

  const form = new URLSearchParams({
    username: parsed.data.email,
    password: parsed.data.password,
  });
  const login = await fetchBackend(`${userServiceUrl}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form.toString(),
  });
  if (!login.ok) return relayBackendResponse(login);

  const tokens = await login.json().catch(() => null);
  if (
    typeof tokens?.access_token !== "string" ||
    typeof tokens?.refresh_token !== "string" ||
    tokens?.token_type !== "bearer"
  ) {
    return Response.json(
      { detail: "The authentication service returned an invalid response." },
      { status: 502 },
    );
  }

  const authorization = requireAdmin ? await authorizeAdminToken(tokens.access_token) : null;
  if (authorization && "response" in authorization) return authorization.response;

  let user;
  if (authorization) {
    user = authorization.user;
  } else {
    const profile = await fetchBackend(`${userServiceUrl}/users/me`, {
      headers: { Authorization: `Bearer ${tokens.access_token}` },
    });
    if (!profile.ok) return relayBackendResponse(profile);

    const parsedProfile = userSchema.safeParse(await profile.json().catch(() => null));
    if (!parsedProfile.success) {
      return Response.json(
        { detail: "The authentication service returned an invalid profile." },
        { status: 502 },
      );
    }
    user = parsedProfile.data;
  }

  const cookieStore = await cookies();
  const secure = process.env.NODE_ENV === "production";
  cookieStore.set(accessCookie, tokens.access_token, {
    httpOnly: true,
    secure,
    sameSite: "lax",
    path: "/",
    maxAge: 30 * 60,
  });
  cookieStore.set(refreshCookie, tokens.refresh_token, {
    httpOnly: true,
    secure,
    sameSite: "lax",
    path: "/",
    maxAge: 7 * 24 * 60 * 60,
  });

  return Response.json(user);
}
