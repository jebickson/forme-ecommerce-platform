import { signIn } from "@/lib/server/sign-in";

export async function POST(request: Request): Promise<Response> {
  const contentType = request.headers.get("content-type")?.split(";")[0].trim();
  if (contentType !== "application/json") {
    return Response.json({ detail: "Send credentials as JSON." }, { status: 415 });
  }
  return signIn(request, true);
}
