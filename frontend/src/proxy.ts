import { type NextRequest, NextResponse } from "next/server";

const safeMethods = new Set(["GET", "HEAD", "OPTIONS"]);
const upload = /^\/api\/(?:admin\/)?support\/tickets\/[^/]+\/attachments\/?$/;

export function proxy(request: NextRequest) {
  if (safeMethods.has(request.method)) return NextResponse.next();

  const allowedOrigin = process.env.APP_ORIGIN || request.nextUrl.origin;
  const origin = request.headers.get("origin");
  const referer = request.headers.get("referer");
  const fetchSite = request.headers.get("sec-fetch-site");
  let source = origin;
  if (source === null && referer) {
    try { source = new URL(referer).origin; } catch { source = "invalid"; }
  }
  if (fetchSite === "cross-site" || (source !== null && source !== allowedOrigin)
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

export const config = { matcher: "/api/:path*" };
