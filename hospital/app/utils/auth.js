// app/utils/auth.js
// Minimal, dependency-free JSON Web Token (HS256) sign/verify for the
// eHospital authentication layer. Produces standard JWTs (decodable at
// jwt.io) using only Node's built-in crypto, so no npm install is needed.

const crypto = require("crypto");

const SECRET = process.env.JWT_SECRET || "eHospital-dev-secret-change-me";
const DEFAULT_TTL_SECONDS = 60 * 60 * 8; // 8 hours

function b64url(buf) {
  return Buffer.from(buf)
    .toString("base64")
    .replace(/=/g, "")
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
}

function b64urlJson(obj) {
  return b64url(JSON.stringify(obj));
}

function hmac(data) {
  return crypto
    .createHmac("sha256", SECRET)
    .update(data)
    .digest("base64")
    .replace(/=/g, "")
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
}

// sign({ id, role, email }) -> "xxxxx.yyyyy.zzzzz"
function sign(payload, ttlSeconds = DEFAULT_TTL_SECONDS) {
  const header = { alg: "HS256", typ: "JWT" };
  const now = Math.floor(Date.now() / 1000);
  const body = { ...payload, iat: now, exp: now + ttlSeconds };
  const data = `${b64urlJson(header)}.${b64urlJson(body)}`;
  return `${data}.${hmac(data)}`;
}

// verify(token) -> payload, or throws if invalid/expired.
function verify(token) {
  if (!token || typeof token !== "string") throw new Error("No token");
  const parts = token.split(".");
  if (parts.length !== 3) throw new Error("Malformed token");
  const [headerB64, bodyB64, sig] = parts;
  const expected = hmac(`${headerB64}.${bodyB64}`);

  const a = Buffer.from(sig);
  const b = Buffer.from(expected);
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
    throw new Error("Invalid signature");
  }

  const payload = JSON.parse(
    Buffer.from(bodyB64.replace(/-/g, "+").replace(/_/g, "/"), "base64").toString()
  );
  if (payload.exp && Math.floor(Date.now() / 1000) > payload.exp) {
    throw new Error("Token expired");
  }
  return payload;
}

module.exports = { sign, verify };
