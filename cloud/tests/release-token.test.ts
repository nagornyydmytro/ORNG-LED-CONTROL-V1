import { describe, expect, it } from "vitest";
import worker from "../src/index";
import { hashPassword } from "../src/auth/password";
import { hashReleaseToken } from "../src/auth/releaseToken";
import { createMemoryEnv } from "./helpers/memoryEnv";

const TOKEN = "orng_rel_unit-test-token-not-a-real-credential";

async function envWithToken() {
  return createMemoryEnv({
    ENVIRONMENT: "production",
    DEV_BYPASS_ACCESS: "",
    ADMIN_USERNAME: "y3k_notfound",
    ADMIN_PASSWORD_HASH: await hashPassword("unit-test-password-not-prod"),
    ADMIN_SESSION_SECRET: "unit-admin-session-secret",
    ADMIN_HOST: "light.orng.wtf",
    RELEASE_TOKEN_HASH: await hashReleaseToken(TOKEN),
  });
}

function call(env: Awaited<ReturnType<typeof envWithToken>>, method: string, path: string, opts: {
  token?: string;
  body?: unknown;
} = {}) {
  const headers: Record<string, string> = { host: "light.orng.wtf" };
  if (opts.token !== undefined) headers.authorization = `Bearer ${opts.token}`;
  if (opts.body !== undefined) headers["content-type"] = "application/json";
  return worker.fetch(
    new Request(`https://light.orng.wtf${path}`, {
      method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    }),
    env,
    {} as ExecutionContext,
  );
}

describe("release token", () => {
  it("reads devices and releases without a cookie", async () => {
    const env = await envWithToken();
    expect((await call(env, "GET", "/admin/devices", { token: TOKEN })).status).toBe(200);
    expect((await call(env, "GET", "/admin/app/releases", { token: TOKEN })).status).toBe(200);
    const me = await call(env, "GET", "/admin/auth/me", { token: TOKEN });
    expect(me.status).toBe(200);
    expect(((await me.json()) as { username: string }).username).toBe("release-token");
  });

  it("rejects a wrong, empty or unconfigured token", async () => {
    const env = await envWithToken();
    expect((await call(env, "GET", "/admin/devices", { token: "nope" })).status).toBe(401);
    expect((await call(env, "GET", "/admin/devices", { token: "" })).status).toBe(401);
    const bare = createMemoryEnv({
      ENVIRONMENT: "production",
      DEV_BYPASS_ACCESS: "",
      ADMIN_USERNAME: "y3k_notfound",
      ADMIN_PASSWORD_HASH: await hashPassword("unit-test-password-not-prod"),
      ADMIN_SESSION_SECRET: "unit-admin-session-secret",
      ADMIN_HOST: "light.orng.wtf",
    });
    expect((await call(bare, "GET", "/admin/devices", { token: TOKEN })).status).toBe(401);
  });

  it("cannot reach anything outside the release scope", async () => {
    const env = await envWithToken();
    for (const [method, path] of [
      ["POST", "/admin/devices/x/revoke"],
      ["POST", "/admin/devices/x/rotate"],
      ["POST", "/admin/pair/approve"],
      ["POST", "/admin/devices/x/assign"],
      ["GET", "/admin/audit"],
      ["POST", "/admin/scenes/orng-bar/publish"],
    ] as const) {
      const res = await call(env, method, path, {
        token: TOKEN,
        ...(method === "POST" ? { body: {} } : {}),
      });
      expect(res.status, `${method} ${path}`).toBe(403);
    }
  });

  it("allows update commands only, and never force", async () => {
    const env = await envWithToken();
    const send = (body: unknown) =>
      call(env, "POST", "/admin/devices/x/command", { token: TOKEN, body });
    for (const type of ["blackout", "disarm", "arm", "select_preset", "restart_runtime", "palette"]) {
      expect((await send({ type, payload: {} })).status, type).toBe(403);
    }
    expect(
      (await send({ type: "apply_app_update", payload: { version: "1", build_id: "b", force: true } })).status,
    ).toBe(403);
    expect(
      (await send({ type: "apply_app_update", payload: { force_unsafe: true } })).status,
    ).toBe(403);
    // Allowed type passes the guard; the unknown device is a later, different error.
    expect((await send({ type: "stage_app_update", payload: {} })).status).not.toBe(403);
    expect((await send({ type: "stage_app_update", payload: {} })).status).not.toBe(401);
  });
});
