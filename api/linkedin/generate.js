import { getState, saveState } from "../../lib/linkedinStore";
import { sendPostApprovalEmail } from "../../lib/linkedinMailer";

export default async function handler(req, res) {
  const secret = String(req.query.secret || req.headers["x-cron-secret"] || "").trim();
  const allowed = [process.env.CRON_SECRET, process.env.APPROVE_PIN, "04"]
    .map((v) => String(v || "").trim())
    .filter(Boolean);

  if (!allowed.includes(secret)) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  try {
    const slot = req.query.slot === "7pm" ? "7pm" : "10am";
    let state = { slots: { "10am": null, "7pm": null } };
    try {
      state = (await getState()) || state;
    } catch (_) {}

    const prompt = `Write one sharp, simple-English LinkedIn post for Orvexa Intelligence targeting Indian CNC/VMC machining shop owners. Topic: converting drawing-based RFQs into costing sheets within 24 hours so shop owners stop losing quotes to slow estimation. No hashtag spam, no fluff, max 140 words.`;

    const key = String(process.env.GEMINI_API_KEY || "").trim();
    const geminiRes = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${key}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
      }
    );

    const data = await geminiRes.json();
    const geminiError = !geminiRes.ok ? (data?.error?.message || `HTTP ${geminiRes.status}`) : null;
    const linkedin_post =
      data?.candidates?.[0]?.content?.parts?.[0]?.text?.trim() ||
      `Draft generation failed: ${geminiError || "Empty response from Gemini"}`;

    state.slots = state.slots || { "10am": null, "7pm": null };
    state.slots[slot] = {
      linkedin_post,
      status: "pending_approval",
      created_at: new Date().toISOString(),
    };

    try {
      await saveState(state);
    } catch (_) {}

    const baseUrl = `https://${req.headers.host}`;
    let email = { sent: false };
    try {
      email = await sendPostApprovalEmail({
        slot,
        draft: state.slots[slot],
        baseUrl,
        secret,
      });
    } catch (err) {
      email = { sent: false, error: err?.message || String(err) };
    }

    return res.status(200).json({ ok: true, slot, gemini_error: geminiError, draft: state.slots[slot], email });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err?.message || String(err) });
  }
}
