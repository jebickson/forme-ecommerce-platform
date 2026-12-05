import { forwardNotificationRequest } from "@/lib/server/notification-proxy";

export async function POST(): Promise<Response> {
  return forwardNotificationRequest("/notifications/read-all", {
    method: "POST",
  });
}
