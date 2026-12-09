import { type NextRequest, NextResponse } from "next/server";

const safeMethods = new Set(["GET", "HEAD", "OPTIONS"]);
const upload = /^\/api\/(?:admin\/)?support\/tickets\/[^/]+\/attachments\/?$/;

function strictDocument(request: NextRequest) {
  const nonce = crypto.randomUUID().replaceAll("-", "");
  const origin = new URL(process.env.APP_ORIGIN || request.nextUrl.origin);
  const socket = `${origin.protocol === "https:" ? "wss:" : "ws:"}//${origin.host}`;
  const localDebug = process.env.NODE_ENV !== "production";
  const policy = [
    "default-src 'none'", "base-uri 'none'", "object-src 'none'", "frame-ancestors 'none'",
    `script-src 'nonce-${nonce}' 'strict-dynamic'${localDebug ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob: https:",
    "font-src 'self' data:", "frame-src https://*.razorpay.com",
    `connect-src 'self' ${socket} https://*.razorpay.com`,
    "worker-src 'self' blob:", "form-action 'self' https://*.razorpay.com",
    "manifest-src 'self'",
  ].join("; ");
  const headers = new Headers(request.headers);
  headers.set("x-csp-nonce", nonce);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

export function proxy(request: NextRequest) {
  if (!request.nextUrl.pathname.startsWith("/api/")) {
    return process.env.STRICT_CSP === "1" ? strictDocument(request) : NextResponse.next();
  }
  if (safeMethods.has(request.method)) return NextResponse.next();

  const allowedOrigin = process.env.APP_ORIGIN || request.nextUrl.origin;
  const origin = request.headers.get("origin");
  const referer = request.headers.get("referer");
  const fetchSite = request.headers.get("sec-fetch-site");
  let source = origin;
  if (source === null && referer) {
    try { source = new URL(referer).origin; } catch { source = "invalid"; }
  }
  const usesSession = request.cookies.has("store_access") || request.cookies.has("store_refresh");
  if (fetchSite === "cross-site" || (source !== null && source !== allowedOrigin)
    || (usesSession && source === null && fetchSite !== "same-origin")
    || (fetchSite === "same-site" && source !== allowedOrigin)) {
    return NextResponse.json({ detail: "Request origin is not allowed." }, { status: 403 });
  }

  const length = request.headers.get("content-length");
  const ceiling = upload.test(request.nextUrl.pathname) ? 6 * 1024 * 1024 : 256 * 1024;
  if (length !== null && /^\d+$/.test(length) && Number(length) > ceiling) {
    return NextResponse.json({ detail: "Request body is too large." }, { status: 413 });
  }
  return NextResponse.next();
}

export const config = { matcher: ["/api/:path*", "/((?!api/|_next/static|_next/image|favicon\\.ico$).*)"] };
