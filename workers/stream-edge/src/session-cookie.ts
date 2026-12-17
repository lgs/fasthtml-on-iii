const SESSION_ID = /^[0-9a-f]{64}$/;
const SIGNED_COOKIE = /^([A-Za-z0-9+/]+={0,2})\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/;

/** Extract only the existing opaque bearer token, never trust cookie claims.
 * Starlette wraps that same token in a signed base64 JSON session cookie.
 * The edge already accepts raw tokens; the cookie envelope is just transport.
 * Every extracted token MUST be checked by auth::verify before any response
 * or task access. That service remains the authority for identity and expiry.
 */
export function sessionToken(cookieHeader: string): string | null {
  const match = /(?:^|;\s*)taskflow_session=([^;\s]+)/.exec(cookieHeader);
  if (!match || match[1].length > 4096) return null;
  try {
    const value = decodeURIComponent(match[1]);
    if (SESSION_ID.test(value)) return value;
    const signed = SIGNED_COOKIE.exec(value);
    if (!signed) return null;
    const session = JSON.parse(Buffer.from(signed[1], 'base64').toString('utf8'));
    return typeof session?.session_id === 'string' && SESSION_ID.test(session.session_id)
      ? session.session_id : null;
  } catch { return null; }
}
