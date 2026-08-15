import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

const BACKEND_BASE_URL =
  process.env.DEER_FLOW_INTERNAL_GATEWAY_BASE_URL ??
  process.env.NEXT_PUBLIC_BACKEND_BASE_URL ??
  "http://127.0.0.1:8001";

function validateNextParam(next: FormDataEntryValue | null): string {
  if (typeof next !== "string") return "/workspace";
  if (!next.startsWith("/") || next.startsWith("//") || next.includes(":")) {
    return "/workspace";
  }
  return next;
}

function requestOrigin(request: NextRequest): string {
  const host = request.headers.get("host");
  const proto = request.headers.get("x-forwarded-proto") ?? "http";
  return host ? `${proto}://${host}` : request.nextUrl.origin;
}

function redirectTo(request: NextRequest, path: string, status = 303) {
  return NextResponse.redirect(new URL(path, requestOrigin(request)), status);
}

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const username = formData.get("username");
  const password = formData.get("password");
  const next = validateNextParam(formData.get("next"));

  if (typeof username !== "string" || typeof password !== "string") {
    return redirectTo(request, "/login?error=invalid_credentials");
  }

  try {
    const response = await fetch(
      new URL("/api/v1/auth/login/local", BACKEND_BASE_URL),
      {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
          username: username.trim(),
          password,
        }),
        redirect: "manual",
      },
    );

    if (!response.ok) {
      const error =
        response.status === 429
          ? "too_many_login_attempts"
          : "invalid_credentials";
      const loginUrl = new URL("/login", requestOrigin(request));
      loginUrl.searchParams.set("error", error);
      loginUrl.searchParams.set("next", next);
      return NextResponse.redirect(loginUrl, 303);
    }

    const result = redirectTo(request, next);
    const setCookie = response.headers.get("set-cookie");
    if (setCookie) {
      result.headers.set("set-cookie", setCookie);
    }
    return result;
  } catch {
    const loginUrl = new URL("/login", requestOrigin(request));
    loginUrl.searchParams.set("error", "network_error");
    loginUrl.searchParams.set("next", next);
    return NextResponse.redirect(loginUrl, 303);
  }
}
