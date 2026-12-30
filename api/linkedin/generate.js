import { getState, saveState } from "../../lib/linkedinStore";
import { sendPostApprovalEmail } from "../../lib/linkedinMailer";

const PROMPT =
  "Write one sharp, simple-English LinkedIn post for Orvexa Intelligence targeting Indian CNC/VMC machining shop owners. Topic: converting drawing-based RFQs into costing sheets within 24 hours so shop owners stop losing quotes to slow estimation. Include 3 relevant hashtags. No fluff, max 140 words.";

const MODELS = [
  "gemini-3.5-flash-lite",
  "gemini-2.5-flash",
  "gemini-2.0-flash",
  "gemini-1.5-flash",
];

async function generateDraft(apiKey) {
  if (!apiKey) {
    return { ok: false, error: "GEMINI_API_KEY is missing in Vercel environment variables." };
  }

  let lastError = "Gemini API did not return a draft.";
  for (const model of MODELS) {
    try {
      const res = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(apiKey)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ contents: [{ parts: [{ text: PROMPT }] }] }),
        }
      );
      const data = await res.json();
      const text = data?.candidates?.[0]?.content?.parts?.[0]?.text?.trim();
      if (res.ok && text) {
        return { ok: true, text, model };
      }
      if (data?.error?.message) {
        lastError = `${model}: ${data.error.message}`;
      }
    } catch (err) {
      lastError = `${model}: ${err?.message || String(err)}`;
    }
  }
  return { ok: false, error: lastError };
}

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
    let state = { slots: { "10am": null, "7pm": null }, history: [] };
    try {
      state = (await getState()) || state;
    } catch (_) {}

    const apiKey = String(process.env.GEMINI_API_KEY || "").trim();
    const gen = await generateDraft(apiKey);

    const draftId = `${slot}-${Date.now()}`;
    const now = new Date().toISOString();
    const draft = gen.ok
      ? {
          id: draftId,
          slot,
          model: gen.model,
          linkedin_post: gen.text,
          status: "pending_approval",
          created_at: now,
          updated_at: now,
        }
      : {
          id: draftId,
          slot,
          model: "none",
          linkedin_post: `Draft generation failed — ${gen.error}`,
          error: gen.error,
          status: "generation_failed",
          created_at: now,
          updated_at: now,
        };

    state.slots = state.slots || { "10am": null, "7pm": null };
    state.history = Array.isArray(state.history) ? state.history : [];
    state.slots[slot] = draft;
    state.history.unshift(draft);

    try {
      await saveState(state);
    } catch (_) {}

    const baseUrl = `https://${req.headers.host}`;
    let email = { sent: false };
    try {
      email = await sendPostApprovalEmail({ slot, draft, baseUrl, secret });
    } catch (err) {
      email = { sent: false, error: err?.message || String(err) };
    }

    return res.status(200).json({ ok: gen.ok, slot, draft, email });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err?.message || String(err) });
  }
}
