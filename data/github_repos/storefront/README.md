# storefront

E-commerce Platform (Project B) — Northwind Labs (fictional). Synthetic demo
repository.

Multi-tenant storefront API in TypeScript / Node.js 20.

## Implemented
- AuthHarbor OAuth2 / OIDC JWT verification (RS256, JWKS) — `src/auth/jwt.ts`
- Checkout: pricing, tax, PayLane payment authorization — `src/checkout/checkout.ts`

## Not yet implemented
- Customer notifications (email / SMS / push) — see
  `notification_requirement.md` in the project documents. There is no
  notification code in this repository.

## Run
```bash
npm install
npm test
npm run dev        # http://127.0.0.1:3100
```
`npm run dev` uses local stand-ins (`src/dev/local.ts`) for AuthHarbor, PayLane
and the event bus. There are no production PayLane or EventStream clients yet.

```bash
AUTH=$(curl -s localhost:3100/dev/token | node -pe 'JSON.parse(require("fs").readFileSync(0)).authorization')
curl -X POST localhost:3100/v1/checkout -H "authorization: $AUTH" -H 'content-type: application/json' \
  -d '{"items":[{"sku":"MUG","unitPriceCents":1200,"quantity":2}],"paymentToken":"tok_ok"}'
curl localhost:3100/dev/events
```
Payment token `tok_declined` returns 402.
