import { describe, expect, it, vi } from "vitest";
import { checkout, CheckoutError, computeTax, priceCart } from "../src/checkout/checkout.js";
import { principalFromClaims } from "../src/auth/jwt.js";

const principal = { subject: "shopper-1", tenantId: "tenant-acme", scopes: ["checkout"] };

describe("priceCart", () => {
  it("sums line items", () => {
    expect(priceCart([{ sku: "A", unitPriceCents: 1000, quantity: 2 }])).toBe(2000);
  });
  it("rejects empty carts", () => {
    expect(() => priceCart([])).toThrow(CheckoutError);
  });
});

describe("computeTax", () => {
  it("rounds to cents", () => {
    expect(computeTax(999, 0.0825)).toBe(82);
  });
});

describe("checkout", () => {
  it("authorizes payment and publishes events scoped to tenant", async () => {
    const gateway = { authorize: vi.fn().mockResolvedValue({ authId: "auth-9" }) };
    const events = { publish: vi.fn().mockResolvedValue(undefined) };
    const order = await checkout(principal, [{ sku: "A", unitPriceCents: 500, quantity: 1 }],
      0.1, "tok", gateway, events, () => "order-1");
    expect(order.status).toBe("paid");
    expect(order.totalCents).toBe(550);
    expect(gateway.authorize).toHaveBeenCalledWith("tenant-acme", 550, "tok");
    expect(events.publish).toHaveBeenCalledWith("order.paid", { orderId: "order-1", tenantId: "tenant-acme" });
  });
});

describe("principalFromClaims", () => {
  it("requires tenant_id", () => {
    expect(() => principalFromClaims({ sub: "u1" })).toThrow();
  });
});
