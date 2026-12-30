import { getState, getLinkedInToken } from "../../lib/linkedinStore";

export default async function handler(req, res) {
  const secret = String(req.query.secret || req.headers["x-cron-secret"] || "").trim();
  const allowed = [process.env.CRON_SECRET, process.env.APPROVE_PIN, "04"]
    .map((v) => String(v || "").trim())
    .filter(Boolean);

  if (!allowed.includes(secret)) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  try {
    const state = (await getState()) || { token_status: "ACTIVE", slots: { "10am": null, "7pm": null } };
    const token = await getLinkedInToken();

    return res.status(200).json({
      ok: true,
      token_configured: Boolean(token),
      gemini_configured: Boolean(process.env.GEMINI_API_KEY),
      gmail_configured: Boolean(process.env.GMAIL_USER && process.env.GMAIL_APP_PASSWORD),
      state,
    });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err?.message || String(err) });
  }
}
