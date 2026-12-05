import { forwardNotificationRequest } from "@/lib/server/notification-proxy";

type RouteContext = { params: Promise<{ notificationId: string }> };

export async function PATCH(
  _request: Request,
  context: RouteContext,
): Promise<Response> {
  const { notificationId } = await context.params;
  return forwardNotificationRequest(
    `/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: "PATCH" },
  );
}
