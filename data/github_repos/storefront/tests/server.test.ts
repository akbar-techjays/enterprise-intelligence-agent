import { describe, expect, it } from "vitest";
import { buildServer } from "../src/server.js";
import { createLocalIssuer, MemoryEventPublisher, SandboxPaymentGateway } from "../src/dev/local.js";

async function setup() {
  const issuer = await createLocalIssuer();
  const events = new MemoryEventPublisher();
  const app = buildServer({
    auth: issuer.config, gateway: new SandboxPaymentGateway(), events, taxRate: 0.1, dev: { issuer, events },
  });
  const token = (scope = "checkout") => issuer.mint({ sub: "shopper-1", tenantId: "tenant-acme", scope });
  return { app, events, token };
}

const items = [{ sku: "A", unitPriceCents: 500, quantity: 2 }];

describe("POST /v1/checkout", () => {
  it("creates a paid order for a valid token", async () => {
    const { app, events, token } = await setup();
    const res = await app.inject({
      method: "POST", url: "/v1/checkout",
      headers: { authorization: `Bearer ${await token()}` },
      payload: { items, paymentToken: "tok_ok" },
    });
    expect(res.statusCode).toBe(201);
    expect(res.json()).toMatchObject({ status: "paid", totalCents: 1100, tenantId: "tenant-acme" });
    expect(events.events.map((e) => e.topic)).toEqual(["order.created", "order.paid"]);
  });

  it("rejects a missing token with 401", async () => {
    const { app } = await setup();
    const res = await app.inject({ method: "POST", url: "/v1/checkout", payload: { items, paymentToken: "t" } });
    expect(res.statusCode).toBe(401);
  });

  it("rejects a token without the checkout scope with 403", async () => {
    const { app, token } = await setup();
    const res = await app.inject({
      method: "POST", url: "/v1/checkout",
      headers: { authorization: `Bearer ${await token("profile")}` },
      payload: { items, paymentToken: "t" },
    });
    expect(res.statusCode).toBe(403);
  });

  it("returns 400 for an invalid body and 402 for a declined payment", async () => {
    const { app, token } = await setup();
    const headers = { authorization: `Bearer ${await token()}` };
    const bad = await app.inject({ method: "POST", url: "/v1/checkout", headers, payload: { items: [] } });
    expect(bad.statusCode).toBe(400);
    const declined = await app.inject({
      method: "POST", url: "/v1/checkout", headers, payload: { items, paymentToken: "tok_declined" },
    });
    expect(declined.statusCode).toBe(402);
  });
});
