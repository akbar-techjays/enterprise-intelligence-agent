/**
 * Local-development stand-ins for the external services (AuthHarbor, PayLane,
 * EventStream). Used only when the server runs with STOREFRONT_DEV=1.
 */
import { createLocalJWKSet, exportJWK, generateKeyPair, SignJWT } from "jose";
import { STOREFRONT_AUDIENCE, type TokenVerifierConfig } from "../auth/jwt.js";
import type { EventPublisher, PaymentGateway } from "../checkout/checkout.js";

export const DEV_ISSUER = "http://localhost/dev-issuer";

export interface LocalIssuer {
  config: TokenVerifierConfig;
  mint(claims: { sub: string; tenantId: string; scope: string }): Promise<string>;
}

/** An in-process RS256 issuer, so local tokens go through the real verification path. */
export async function createLocalIssuer(): Promise<LocalIssuer> {
  const { publicKey, privateKey } = await generateKeyPair("RS256");
  const jwk = { ...(await exportJWK(publicKey)), kid: "dev-1", alg: "RS256" };
  return {
    config: { keySet: createLocalJWKSet({ keys: [jwk] }), issuer: DEV_ISSUER, audience: STOREFRONT_AUDIENCE },
    mint: ({ sub, tenantId, scope }) =>
      new SignJWT({ tenant_id: tenantId, scope })
        .setProtectedHeader({ alg: "RS256", kid: "dev-1" })
        .setSubject(sub)
        .setIssuer(DEV_ISSUER)
        .setAudience(STOREFRONT_AUDIENCE)
        .setIssuedAt()
        .setExpirationTime("1h")
        .sign(privateKey),
  };
}

export class PaymentDeclinedError extends Error {}

/** Approves every payment except the token "tok_declined". */
export class SandboxPaymentGateway implements PaymentGateway {
  async authorize(_tenantId: string, _amountCents: number, paymentToken: string) {
    if (paymentToken === "tok_declined") throw new PaymentDeclinedError("payment declined");
    return { authId: `sandbox-${crypto.randomUUID()}` };
  }
}

/** Keeps published events in memory so they can be inspected at GET /dev/events. */
export class MemoryEventPublisher implements EventPublisher {
  readonly events: { topic: string; payload: Record<string, unknown> }[] = [];
  async publish(topic: string, payload: Record<string, unknown>) {
    this.events.push({ topic, payload });
  }
}
