import { base64url, EncryptJWT, jwtDecrypt } from "jose";

/** The app's own origin: the OIDC redirect, the post-logout redirect and the CSRF check. */
export const appOrigin =
  process.env.RAINDEER_WEB_ORIGIN ?? "http://localhost:3100";

export const SESSION_COOKIE = "raindeer_session";
/** PKCE verifier, state and return path between login and callback. */
export const LOGIN_COOKIE = "raindeer_login";

export type Session = {
  accessToken: string;
  refreshToken: string;
  /** Access token expiry, seconds since the epoch. */
  expiresAt: number;
};

export type LoginState = { verifier: string; state: string; returnTo: string };

export const cookieOptions = {
  httpOnly: true,
  sameSite: "lax",
  // Plain HTTP only for the local origin (localhost or 127.0.0.1).
  secure: appOrigin.startsWith("https:"),
  path: "/",
} as const;

function key(): Uint8Array {
  const value = process.env.RAINDEER_WEB_SESSION_KEY;
  const bytes = value ? base64url.decode(value) : new Uint8Array();
  if (bytes.length !== 32)
    throw new Error("RAINDEER_WEB_SESSION_KEY must be 32 bytes, base64url");
  return bytes;
}

/** Encrypts `payload` as a compact JWE (`dir`, `A256GCM`, ADR-0026); expires after `maxAge` s. */
export async function seal(
  payload: Session | LoginState,
  maxAge?: number,
): Promise<string> {
  const jwt = new EncryptJWT(payload).setProtectedHeader({
    alg: "dir",
    enc: "A256GCM",
  });
  if (maxAge) jwt.setExpirationTime(`${maxAge}s`);
  return jwt.encrypt(key());
}

/** The payload sealed in `value`; null when missing, tampered with, expired or under another key. */
export async function unseal<T extends Session | LoginState = Session>(
  value: string | undefined,
): Promise<T | null> {
  if (!value) return null;
  const secret = key();
  try {
    return (await jwtDecrypt(value, secret)).payload as unknown as T;
  } catch {
    return null;
  }
}
