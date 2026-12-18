/**
 * Machine credential for the release pipeline only.
 *
 * A Bearer token whose SHA-256 is stored as the Worker secret RELEASE_TOKEN_HASH.
 * It reaches a fixed list of read routes and the app-release publish / assign /
 * rollback routes, plus the update commands below. It cannot change scenes,
 * pairing, credentials or lights, and it can never ask the device to skip its
 * safe-state wait (force / force_unsafe).
 */

import type { Env } from "../env";
import { errorJson } from "../env";

export const RELEASE_ACTOR = "release-token";

const RELEASE_COMMANDS: ReadonlySet<string> = new Set([
  "request_state",
  "check_app_update",
  "stage_app_update",
  "apply_app_update",
  "cancel_staged_update",
  "open_maintenance_window",
  "rollback_app_update",
]);

const GET_ROUTES: readonly RegExp[] = [
  /^\/admin\/auth\/me$/,
  /^\/admin\/devices$/,
  /^\/admin\/devices\/[^/]+$/,
  /^\/admin\/devices\/[^/]+\/live$/,
  /^\/admin\/devices\/[^/]+\/commands$/,
  /^\/admin\/app\/releases$/,
  /^\/admin\/app\/events$/,
];

const POST_ROUTES: readonly RegExp[] = [
  /^\/admin\/app\/releases\/publish$/,
  /^\/admin\/installations\/[^/]+\/app\/(assign|rollback)$/,
];

const COMMAND_ROUTE = /^\/admin\/devices\/[^/]+\/command$/;

function hex(bytes: ArrayBuffer): string {
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function sameString(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export function bearerToken(request: Request): string | null {
  const header = request.headers.get("authorization") ?? "";
  const match = /^Bearer\s+(\S+)$/i.exec(header);
  return match ? match[1]! : null;
}

export async function hashReleaseToken(token: string): Promise<string> {
  return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token)));
}

/**
 * Returns null when the request is allowed, or the error response.
 * Call only when a Bearer header is present.
 */
export async function authorizeReleaseToken(
  request: Request,
  env: Env,
  path: string,
): Promise<Response | null> {
  const expected = (env.RELEASE_TOKEN_HASH ?? "").trim().toLowerCase();
  const token = bearerToken(request);
  if (!expected || !token) {
    return errorJson(401, "unauthorized", "Login required");
  }
  const given = await hashReleaseToken(token);
  if (!sameString(given, expected)) {
    return errorJson(401, "unauthorized", "Login required");
  }
  const method = request.method;
  const allowedRoute =
    (method === "GET" && GET_ROUTES.some((re) => re.test(path))) ||
    (method === "POST" && POST_ROUTES.some((re) => re.test(path)));
  if (allowedRoute) return null;
  if (method === "POST" && COMMAND_ROUTE.test(path)) {
    let body: { type?: unknown; payload?: Record<string, unknown> } = {};
    try {
      body = ((await request.clone().json()) ?? {}) as typeof body;
    } catch {
      return errorJson(400, "bad_request", "JSON body required");
    }
    const type = typeof body.type === "string" ? body.type : "";
    if (!RELEASE_COMMANDS.has(type)) {
      return errorJson(403, "forbidden_scope", "Release token cannot send this command");
    }
    const payload = body.payload ?? {};
    if (payload.force || payload.force_unsafe) {
      return errorJson(403, "forbidden_scope", "Release token cannot force an update");
    }
    return null;
  }
  return errorJson(403, "forbidden_scope", "Release token cannot use this route");
}
