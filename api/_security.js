const crypto = require('crypto');

function safeCompareSecret(provided, expected) {
  if (typeof expected !== 'string' || !expected) return false;
  const left = Buffer.from(String(provided || '').trim(), 'utf8');
  const right = Buffer.from(expected.trim(), 'utf8');
  if (left.length !== right.length || left.length === 0) return false;
  return crypto.timingSafeEqual(left, right);
}

const requestBuckets = new Map();

function allowRequest(req, bucket, limit = 12, windowMs = 10 * 60 * 1000) {
  const forwarded = req.headers && req.headers['x-forwarded-for'];
  const ip = String(forwarded || (req.socket && req.socket.remoteAddress) || 'unknown')
    .split(',')[0].trim().slice(0, 80);
  const key = `${bucket}:${ip}`;
  const now = Date.now();
  const current = requestBuckets.get(key);
  if (!current || now - current.startedAt >= windowMs) {
    requestBuckets.set(key, { startedAt: now, count: 1 });
    return true;
  }
  if (current.count >= limit) return false;
  current.count += 1;
  return true;
}

function setSecurityHeaders(res) {
  res.setHeader('Cache-Control', 'no-store, max-age=0');
  res.setHeader('Pragma', 'no-cache');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader('X-Frame-Options', 'DENY');
}

function isSameOriginRequest(req) {
  const origin = req.headers && req.headers.origin;
  if (!origin) return true; // non-browser clients may not send Origin
  try {
    const originHost = new URL(origin).host.toLowerCase();
    const requestHost = String(
      (req.headers && (req.headers['x-forwarded-host'] || req.headers.host)) || ''
    ).split(',')[0].trim().toLowerCase();
    return Boolean(requestHost) && originHost === requestHost;
  } catch (_) {
    return false;
  }
}

module.exports = { safeCompareSecret, setSecurityHeaders, isSameOriginRequest, allowRequest };
