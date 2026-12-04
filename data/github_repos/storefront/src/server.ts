/**
 * HTTP server for the storefront API.
 *
 *   GET  /health
 *   POST /v1/checkout     Bearer token with the `checkout` scope
 *
 * With STOREFRONT_DEV=1 it uses local stand-ins for AuthHarbor, PayLane and the
 * event bus, and adds GET /dev/token and GET /dev/events. Without it, there are
 * no production PayLane or EventStream clients yet, so the server refuses to start.
 */
import Fastify, { type FastifyInstance } from "fastify";
import { pathToFileURL } from "node:url";
import { z } from "zod";
import { AuthError, requireScope, verifyAccessToken, type TokenVerifierConfig } from "./auth/jwt.js";
import { checkout, CheckoutError, type EventPublisher, type PaymentGateway } from "./checkout/checkout.js";
import {
  createLocalIssuer, MemoryEventPublisher, PaymentDeclinedError, SandboxPaymentGateway, type LocalIssuer,
} from "./dev/local.js";

const CheckoutBody = z.object({
  items: z.array(z.object({
    sku: z.string().min(1),
    unitPriceCents: z.number().int().nonnegative(),
    quantity: z.number().int(),
  })).min(1),
  paymentToken: z.string().min(1),
});

export interface ServerDeps {
  auth: TokenVerifierConfig;
  gateway: PaymentGateway;
  events: EventPublisher;
  taxRate: number;
  dev?: { issuer: LocalIssuer; events: MemoryEventPublisher };
}

export function buildServer(deps: ServerDeps): FastifyInstance {
  const app = Fastify({ logger: true });

  app.setErrorHandler((err, _req, reply) => {
    if (err instanceof AuthError) return reply.status(err.status).send({ error: err.message });
    if (err instanceof z.ZodError) return reply.status(400).send({ error: "invalid body", issues: err.issues });
    if (err instanceof CheckoutError) return reply.status(400).send({ error: err.message });
    if (err instanceof PaymentDeclinedError) return reply.status(402).send({ error: err.message });
    app.log.error(err);
    return reply.status(500).send({ error: "internal error" });
  });

  app.get("/health", async () => ({ status: "ok" }));

  app.post("/v1/checkout", async (req, reply) => {
    const principal = await verifyAccessToken(req.headers.authorization, deps.auth);
    requireScope(principal, "checkout");
    const body = CheckoutBody.parse(req.body);
    const order = await checkout(principal, body.items, deps.taxRate, body.paymentToken,
      deps.gateway, deps.events);
    return reply.status(201).send(order);
  });

  if (deps.dev) {
    const { issuer, events } = deps.dev;
    app.get("/dev/token", async (req) => {
      const q = req.query as Record<string, string | undefined>;
      const token = await issuer.mint({
        sub: q.sub ?? "shopper-1", tenantId: q.tenant ?? "tenant-acme", scope: q.scope ?? "checkout",
      });
      return { token, authorization: `Bearer ${token}` };
    });
    app.get("/dev/events", async () => events.events);
  }
  return app;
}

async function main() {
  const port = Number(process.env.PORT ?? 3100);
  const taxRate = Number(process.env.TAX_RATE ?? 0.0825);
  if (process.env.STOREFRONT_DEV !== "1") {
    console.error("Only local development mode exists so far: set STOREFRONT_DEV=1.");
    process.exit(1);
  }
  const issuer = await createLocalIssuer();
  const events = new MemoryEventPublisher();
  const app = buildServer({
    auth: issuer.config, gateway: new SandboxPaymentGateway(), events, taxRate, dev: { issuer, events },
  });
  await app.listen({ host: process.env.HOST ?? "127.0.0.1", port });
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
