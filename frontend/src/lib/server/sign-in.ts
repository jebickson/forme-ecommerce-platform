import "server-only";

import { authorizeAdminToken } from "@/lib/server/auth";
import { loginSchema } from "@/lib/schemas";
import {
  fetchBackend,
  relayBackendResponse,
  userServiceUrl,
} from "@/lib/server/backend";
import { userSchema } from "@/lib/server/user-schema";
import { isSessionTokens, setSessionCookies } from "@/lib/server/session-cookies";
import { readBody } from "@/lib/server/request-body";

export async function signIn(request: Request, requireAdmin = false): Promise<Response> {
  const body = await readBody(request, 8192);
  if (body === null) return Response.json({ detail: "Request body is too large." }, { status: 413 });
  let payload: unknown;
  try { payload = JSON.parse(new TextDecoder().decode(body)); } catch { payload = null; }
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
  if (parsed.data.otp) form.set("otp", parsed.data.otp);
  const login = await fetchBackend(`${userServiceUrl}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form.toString(),
  });
  if (!login.ok) return relayBackendResponse(login);

  const tokens = await login.json().catch(() => null);
  if (!isSessionTokens(tokens)) {
    return Response.json(
      { detail: "The authentication service returned an invalid response." },
      { status: 502 },
    );
  }

  const authorization = requireAdmin ? await authorizeAdminToken(tokens.access_token) : null;
  if (authorization && "response" in authorization) {
    await fetchBackend(`${userServiceUrl}/auth/logout`, {
      method: "POST", headers: { Authorization: `Bearer ${tokens.access_token}` },
    });
    return authorization.response;
  }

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

  await setSessionCookies(tokens);
  return Response.json(user, { headers: { "Cache-Control": "no-store" } });
}
