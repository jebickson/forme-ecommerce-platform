import { signIn } from "@/lib/server/sign-in";

export async function POST(request: Request): Promise<Response> {
  return signIn(request);
}
