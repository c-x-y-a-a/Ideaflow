import type { NextRequest } from "next/server";

const BACKEND_BASE_URL =
  process.env.DEER_FLOW_INTERNAL_GATEWAY_BASE_URL ??
  process.env.NEXT_PUBLIC_BACKEND_BASE_URL ??
  "http://127.0.0.1:8001";

async function proxyRequest(request: NextRequest) {
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("connection");
  headers.delete("content-length");

  const target = new URL("/api/models", BACKEND_BASE_URL);
  target.search = request.nextUrl.search;
  const response = await fetch(target, {
    method: request.method,
    headers,
    redirect: "manual",
  });

  return new Response(await response.arrayBuffer(), {
    status: response.status,
    headers: response.headers,
  });
}

export async function GET(request: NextRequest) {
  return proxyRequest(request);
}
