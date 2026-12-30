export default async function handler(req, res) {
  const secret = String(req.query.secret || req.headers["x-cron-secret"] || "").trim();
  const approvePin = String(process.env.APPROVE_PIN || "").trim();
  const cronSecret = String(process.env.CRON_SECRET || "").trim();

  const report = {
    ok: true,
    timestamp: new Date().toISOString(),
    request: {
      method: req.method,
      got_secret_length: secret.length,
      got_secret_matches_04: secret === "04",
      got_secret_matches_APPROVE_PIN: Boolean(approvePin && secret === approvePin),
      got_secret_matches_CRON_SECRET: Boolean(cronSecret && secret === cronSecret),
    },
    env_present: {
      APPROVE_PIN: Boolean(approvePin),
      APPROVE_PIN_length: approvePin.length,
      CRON_SECRET: Boolean(cronSecret),
      GEMINI_API_KEY: Boolean(process.env.GEMINI_API_KEY),
      LINKEDIN_ACCESS_TOKEN: Boolean(process.env.LINKEDIN_ACCESS_TOKEN),
      UPSTASH_REDIS_REST_URL: Boolean(process.env.UPSTASH_REDIS_REST_URL),
      UPSTASH_REDIS_REST_TOKEN: Boolean(process.env.UPSTASH_REDIS_REST_TOKEN),
    },
    store_check: { ok: false, error: null },
  };

  try {
    const store = await import("../../lib/linkedinStore");
    const state = await store.getState();
    report.store_check = {
      ok: true,
      has_10am_slot: Boolean(state?.slots?.["10am"]),
      has_7pm_slot: Boolean(state?.slots?.["7pm"]),
      token_status: state?.token_status || "UNKNOWN",
    };
  } catch (err) {
    report.store_check = {
      ok: false,
      error: err?.message || String(err),
    };
  }

  return res.status(200).json(report);
}
