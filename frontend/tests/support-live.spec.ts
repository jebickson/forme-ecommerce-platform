import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const customerState = process.env.SUPPORT_E2E_CUSTOMER_STATE;
const adminState = process.env.SUPPORT_E2E_ADMIN_STATE;
const otherCustomerState = process.env.SUPPORT_E2E_OTHER_CUSTOMER_STATE;

const ticketButton = (page: Page, subject: string) => page.getByRole("region", { name: "Support requests" }).getByRole("button", { name: new RegExp(subject) });
const composer = (page: Page) => page.getByRole("textbox", { name: "Write a reply" });

test("support workspace and reply APIs require a session", async ({ page }) => {
  await page.goto("/admin/support");
  await expect(page.getByRole("heading", { name: "Sign in to continue" })).toBeVisible();
  const ticket = randomUUID();
  for (const prefix of ["/api/admin/support", "/api/support"]) {
    const reply = await page.request.post(`${prefix}/tickets/${ticket}/messages`, {
      data: { client_message_id: randomUUID(), body: "Unauthenticated support regression" },
    });
    expect(reply.status()).toBe(401);
  }
});

async function createTicket(page: Page, subject: string) {
  await page.getByLabel("Subject").fill(subject);
  await page.getByLabel("How can we help?").fill("Support messaging regression test.");
  const saved = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/support/tickets" && response.request().method() === "POST");
  await page.getByRole("button", { name: "Create request" }).click();
  const response = await saved;
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

test("authenticated support chat sends both ways and preserves conversations", async ({ browser, baseURL }) => {
  test.skip(!customerState || !adminState || !otherCustomerState || process.env.SUPPORT_E2E_SAFE_MAIL !== "1",
    "Provide three authenticated storage states and confirm this test environment uses Mailpit only.");
  test.setTimeout(90_000);
  const contextOptions = { baseURL, ignoreHTTPSErrors: baseURL === "https://localhost:13443" };
  const customer = await browser.newContext({ ...contextOptions, storageState: customerState });
  const admin = await browser.newContext({ ...contextOptions, storageState: adminState });
  const otherCustomer = await browser.newContext({ ...contextOptions, storageState: otherCustomerState });
  try {
    const shopper = await customer.newPage();
    const agent = await admin.newPage();
    const frames = new Map<Page, Set<string>>([[shopper, new Set()], [agent, new Set()]]);
    let shopperSocketBlocked = false;
    await shopper.routeWebSocket(/\/ws\/support\/tickets\//, (route) => {
      if (shopperSocketBlocked) void route.close();
      else route.connectToServer();
    });
    for (const page of [shopper, agent]) {
      page.on("websocket", (socket) => {
        socket.on("framereceived", ({ payload }) => {
          try {
            const event = JSON.parse(payload.toString());
            if (event.type === "message") frames.get(page)?.add(event.message.id);
          } catch { /* Ignore unrelated WebSocket frames. */ }
        });
      });
    }
    await shopper.goto("/support");
    const subject = `Support E2E ${randomUUID()}`;
    const otherSubject = `Support E2E ${randomUUID()}`;
    await createTicket(shopper, otherSubject);
    const ticketId = await createTicket(shopper, subject);
    const customerPath = `/api/support/tickets/${ticketId}`;
    const adminPath = `/api/admin/support/tickets/${ticketId}`;
    async function hasNotification(page: Page, eventType: string) {
      const response = await page.request.get("/api/notifications?limit=100");
      if (!response.ok()) return false;
      const { items } = await response.json() as { items: { event_type: string; data: { ticket_id?: string } }[] };
      return items.some((item) => item.event_type === eventType && item.data.ticket_id === ticketId);
    }
    await expect.poll(() => hasNotification(shopper, "support.ticket.created.v1"), { timeout: 20_000 }).toBe(true);
    await expect.poll(() => hasNotification(agent, "support.ticket.new.v1"), { timeout: 20_000 }).toBe(true);
    expect((await otherCustomer.request.get(customerPath)).status()).toBe(404);
    expect((await otherCustomer.request.get(adminPath)).status()).toBe(403);
    const customerNotifications = await shopper.request.get("/api/notifications?limit=100");
    expect(customerNotifications.ok()).toBe(true);
    const customerNotice = (await customerNotifications.json()).items.find(
      (item: { data: { ticket_id?: string } }) => item.data.ticket_id === ticketId,
    );
    expect(customerNotice).toBeDefined();
    const otherNotifications = await otherCustomer.request.get("/api/notifications?limit=100");
    expect(otherNotifications.ok()).toBe(true);
    expect((await otherNotifications.json()).items.some(
      (item: { data: { ticket_id?: string } }) => item.data.ticket_id === ticketId,
    )).toBe(false);
    expect((await otherCustomer.request.patch(`/api/notifications/${customerNotice.id}/read`)).status()).toBe(404);
    await agent.goto("/admin/support");
    await ticketButton(agent, subject).click();
    await expect(agent.getByText("· Connected", { exact: true })).toBeVisible();
    await expect(shopper.getByText("· Connected", { exact: true })).toBeVisible();

    async function reply(page: Page, path: string, body: string, useKeyboard = false) {
      await composer(page).fill(body);
      const saved = page.waitForResponse((response) => new URL(response.url()).pathname === `${path}/messages` && response.request().method() === "POST");
      if (useKeyboard) await composer(page).press("Enter");
      else await page.getByRole("button", { name: "Send reply" }).click();
      const response = await saved;
      expect(response.status()).toBe(200);
      await expect(composer(page)).toBeEmpty();
      return await response.json() as { id: string; client_message_id: string; body: string };
    }

    const customerBell = shopper.getByRole("link", { name: /^Notifications, / });
    await expect(customerBell).toBeVisible();
    const unreadBeforeReply = Number((await customerBell.getAttribute("aria-label"))?.match(/(\d+) unread/)?.[1] ?? 0);
    const adminReply = await reply(agent, adminPath, "Reply from the support test agent.");
    await expect.poll(() => frames.get(shopper)?.has(adminReply.id)).toBe(true);
    await expect(shopper.getByText(adminReply.body, { exact: true })).toBeVisible();
    const customerReply = await reply(shopper, customerPath, "Reply from the support test customer.", true);
    await expect.poll(() => frames.get(agent)?.has(customerReply.id)).toBe(true);
    await expect(agent.getByText(customerReply.body, { exact: true })).toBeVisible();
    await expect.poll(() => hasNotification(shopper, "support.ticket.reply.v1"), { timeout: 20_000 }).toBe(true);
    await expect.poll(() => hasNotification(agent, "support.ticket.customer_reply.v1"), { timeout: 20_000 }).toBe(true);
    await expect.poll(async () => Number((await customerBell.getAttribute("aria-label"))?.match(/(\d+) unread/)?.[1] ?? 0), {
      timeout: 20_000,
    }).toBeGreaterThan(unreadBeforeReply);
    const customerInbox = await customer.newPage();
    const staffInbox = await admin.newPage();
    for (const [inbox, title, destination] of [
      [customerInbox, "New support reply", "/support"],
      [staffInbox, "Customer replied", "/admin/support"],
    ] as const) {
      await inbox.goto("/notifications");
      const link = inbox.getByRole("article").filter({ has: inbox.getByRole("heading", { name: title, exact: true }) })
        .locator(`a[href="${destination}?ticket=${ticketId}"]`);
      await link.click();
      await expect(inbox.getByText(adminReply.body, { exact: true })).toBeVisible();
      await inbox.close();
    }
    const repeat = await admin.request.post(`${adminPath}/messages`, { data: { body: adminReply.body, client_message_id: adminReply.client_message_id } });
    expect(repeat.status()).toBe(200);
    expect((await repeat.json()).id).toBe(adminReply.id);

    await composer(agent).fill("Private support test note.");
    const noteSaved = agent.waitForResponse((response) => new URL(response.url()).pathname === adminPath && response.request().method() === "PATCH");
    await agent.getByRole("button", { name: "Add internal note" }).click();
    expect((await noteSaved).status()).toBe(200);
    expect(JSON.stringify(await (await customer.request.get(customerPath)).json())).not.toContain("Private support test note.");

    await composer(shopper).fill("Unsent draft");
    await ticketButton(shopper, otherSubject).click();
    await expect(composer(shopper)).toBeEmpty();
    await expect(shopper.getByText(adminReply.body, { exact: true })).toHaveCount(0);
    shopperSocketBlocked = true;
    await shopper.reload();
    await ticketButton(shopper, subject).click();
    await expect(shopper.getByText(adminReply.body, { exact: true })).toBeVisible();
    await expect(shopper.getByText("· Reconnecting", { exact: true })).toBeVisible();
    const offline = await reply(shopper, customerPath, "HTTP reply during WebSocket disconnect.");
    await expect(agent.getByText(offline.body, { exact: true })).toBeVisible();
    const missed = await reply(agent, adminPath, "Support reply during customer disconnect.");
    shopperSocketBlocked = false;
    await expect(shopper.getByText("· Connected", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(shopper.getByText(missed.body, { exact: true })).toBeVisible();
    await agent.reload();
    await ticketButton(agent, subject).click();
    await expect(agent.getByText(offline.body, { exact: true })).toBeVisible();
    await expect(agent.getByText(adminReply.body, { exact: true })).toHaveCount(1);
    const resolved = agent.waitForResponse((response) =>
      new URL(response.url()).pathname === adminPath && response.request().method() === "PATCH",
    );
    await agent.getByRole("combobox", { name: "Ticket status" }).selectOption("Resolved");
    expect((await resolved).status()).toBe(200);
    await expect.poll(() => hasNotification(shopper, "support.ticket.resolved.v1"), { timeout: 20_000 }).toBe(true);
    await shopper.goto("/notifications");
    const resolvedNotification = shopper.getByRole("article")
      .filter({ has: shopper.getByRole("heading", { name: "Support request resolved", exact: true }) })
      .locator(`a[href="/support?ticket=${ticketId}"]`);
    await expect(resolvedNotification).toBeVisible();
    await shopper.reload();
    await expect(resolvedNotification).toBeVisible();

    const mailpitUrl = process.env.SUPPORT_E2E_MAILPIT_URL;
    if (mailpitUrl) {
      const profile = await shopper.request.get("/api/auth/me");
      expect(profile.ok()).toBe(true);
      const { email } = await profile.json() as { email: string };
      const ticket = await shopper.request.get(customerPath);
      expect(ticket.ok()).toBe(true);
      const { reference } = await ticket.json() as { reference: string };
      await expect.poll(async () => {
        const response = await fetch(`${mailpitUrl}/api/v1/messages?limit=100`);
        if (!response.ok) return [];
        const { messages } = await response.json() as { messages: { ID: string; Subject: string; To: { Address: string }[] }[] };
        const titles = new Set(["Support request received", "New support reply", "Support request resolved"]);
        const matching = new Set<string>();
        for (const item of messages) {
          if (!titles.has(item.Subject) || !item.To.some(({ Address }) => Address === email)) continue;
          const detail = await fetch(`${mailpitUrl}/api/v1/message/${item.ID}`);
          if (!detail.ok) continue;
          const { HTML, Text } = await detail.json() as { HTML: string; Text: string };
          if (HTML.includes(`/support?ticket=${ticketId}`) && HTML.includes("JebicksonShop")
            && Text.includes(reference) && Text.includes(subject) && Text.includes("Status:")
            && !HTML.includes("Private support test note.")) matching.add(item.Subject);
        }
        return [...matching].sort();
      }, { timeout: 20_000 }).toEqual(["New support reply", "Support request received", "Support request resolved"]);
    }
  } finally {
    await Promise.all([customer.close(), admin.close(), otherCustomer.close()]);
  }
});
