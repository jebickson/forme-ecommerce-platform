import { forwardNotificationRequest } from "@/lib/server/notification-proxy";

export async function GET(request: Request): Promise<Response> {
  const query = new URL(request.url).searchParams.toString();
  return forwardNotificationRequest(
    `/notifications${query ? `?${query}` : ""}`,
  );
}
