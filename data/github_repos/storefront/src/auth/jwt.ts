/**
 * AuthHarbor (fictional OIDC provider) JWT verification.
 * Access tokens are RS256, validated against the AuthHarbor JWKS endpoint.
 * See project_b ADR-001.
 */
import { createRemoteJWKSet, jwtVerify, type JWTPayload } from "jose";

export const AUTHHARBOR_ISSUER = "https://login.authharbor.example/";
export const STOREFRONT_AUDIENCE = "storefront-api";

const jwks = createRemoteJWKSet(new URL(".well-known/jwks.json", AUTHHARBOR_ISSUER));

export interface Principal {
  subject: string;
  tenantId: string;
  scopes: string[];
}

export class AuthError extends Error {
  constructor(message: string, public readonly status = 401) {
    super(message);
  }
}

export function principalFromClaims(claims: JWTPayload): Principal {
  const tenantId = claims["tenant_id"];
  if (typeof claims.sub !== "string" || typeof tenantId !== "string") {
    throw new AuthError("token missing sub or tenant_id");
  }
  const scope = typeof claims["scope"] === "string" ? (claims["scope"] as string) : "";
  return { subject: claims.sub, tenantId, scopes: scope.split(" ").filter(Boolean) };
}

export async function verifyAccessToken(authorization: string | undefined): Promise<Principal> {
  if (!authorization?.startsWith("Bearer ")) {
    throw new AuthError("missing bearer token");
  }
  const token = authorization.slice("Bearer ".length);
  try {
    const { payload } = await jwtVerify(token, jwks, {
      issuer: AUTHHARBOR_ISSUER,
      audience: STOREFRONT_AUDIENCE,
      algorithms: ["RS256"],
    });
    return principalFromClaims(payload);
  } catch (err) {
    if (err instanceof AuthError) throw err;
    throw new AuthError("invalid access token");
  }
}

export function requireScope(principal: Principal, scope: string): void {
  if (!principal.scopes.includes(scope)) {
    throw new AuthError(`missing scope ${scope}`, 403);
  }
}
