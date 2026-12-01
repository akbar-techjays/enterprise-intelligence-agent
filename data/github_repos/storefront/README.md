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
```
