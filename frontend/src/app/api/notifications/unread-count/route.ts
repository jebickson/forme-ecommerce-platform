import { forwardNotificationRequest } from "@/lib/server/notification-proxy";

export async function GET(): Promise<Response> {
  return forwardNotificationRequest("/notifications/unread-count");
}
