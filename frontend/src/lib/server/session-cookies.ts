import "server-only";

import { cookies } from "next/headers";

export async function clearSessionCookies() {
  const store = await cookies();
  for (const name of ["store_access", "store_refresh"]) {
    store.set(name, "", {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      maxAge: 0,
    });
  }
}
