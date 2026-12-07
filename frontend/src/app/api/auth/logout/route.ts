import { clearSessionCookies } from "@/lib/server/session-cookies";

export async function POST(): Promise<Response> {
  await clearSessionCookies();
  return Response.json({ message: "Signed out on this device." });
}
