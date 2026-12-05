import { authorizeAdmin } from "@/lib/server/auth";

export async function GET(): Promise<Response> {
  const authorization = await authorizeAdmin();
  if ("response" in authorization) {
    if (authorization.response.status === 401) {
      return Response.json({ access: "anonymous" });
    }
    if (authorization.response.status === 403) {
      return Response.json({ access: "forbidden" });
    }
    return authorization.response;
  }

  const { id, email, first_name, last_name } = authorization.user;
  return Response.json({
    access: "admin",
    user: { id, email, first_name, last_name },
  });
}
