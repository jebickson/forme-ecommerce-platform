import { authenticatedBackendRequest } from "@/lib/server/auth";
import { relayBackendResponse, userServiceUrl } from "@/lib/server/backend";
import { profileSchema } from "@/lib/schemas";
import { cookies } from "next/headers";

export async function GET(): Promise<Response> {
  const response = await authenticatedBackendRequest(`${userServiceUrl}/users/me`);
  if (response.status === 401 && !(await cookies()).has("store_refresh")) return Response.json(null);
  return relayBackendResponse(response);
}

export async function PATCH(request: Request): Promise<Response> {
  const payload = await request.json().catch(() => null);
  const parsed = profileSchema.partial().strict().safeParse(payload);
  if (!parsed.success || Object.keys(parsed.data ?? {}).length === 0) {
    return Response.json(
      { detail: "Provide a valid first name or last name." },
      { status: 422 },
    );
  }

  const response = await authenticatedBackendRequest(
    `${userServiceUrl}/users/me`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(parsed.data),
    },
  );
  return relayBackendResponse(response);
}
