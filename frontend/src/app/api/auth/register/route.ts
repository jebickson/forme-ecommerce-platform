import { userRegisterSchema } from "@/lib/schemas";
import {
  fetchBackend,
  relayBackendResponse,
  userServiceUrl,
} from "@/lib/server/backend";

export async function POST(request: Request): Promise<Response> {
  const payload = await request.json().catch(() => null);
  const parsed = userRegisterSchema.safeParse(payload);
  if (!parsed.success) {
    return Response.json(
      { detail: "Please check your registration details." },
      { status: 422 },
    );
  }

  const response = await fetchBackend(`${userServiceUrl}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(parsed.data),
  });
  return relayBackendResponse(response);
}
