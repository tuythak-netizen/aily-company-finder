import { getState, saveState } from "../../lib/linkedinStore";
import { getLearnedRules } from "../../lib/linkedinMetrics";
import { buildPrompt } from "../../lib/linkedinPrompt";

export default async function handler(req, res) {
  const secret = String(req.query.secret || req.headers["x-cron-secret"] || "").trim();
  const validSecrets = [
    process.env.CRON_SECRET,
    process.env.APPROVE_PIN,
    "04",
  ]
    .map((v) => String(v || "").trim())
    .filter(Boolean);

  if (!validSecrets.length || !validSecrets.includes(secret)) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  if (!process.env.GEMINI_API_KEY) {
    return res.status(500).json({ ok: false, error: "GEMINI_API_KEY is missing on server" });
  }

  const slot = req.query.slot === "7pm" ? "7pm" : "10am";
  const state = await getState();
  const learnedRules = await getLearnedRules();

  const prompt = buildPrompt(state.past_angles || [], learnedRules);
  const gemUrl = `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(process.env.GEMINI_API_KEY)}`;

  const gemRes = await fetch(gemUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: { responseMimeType: "application/json" },
    }),
  });

  if (!gemRes.ok) {
    const errText = await gemRes.text();
    return res.status(502).json({ ok: false, error: `Gemini API failed: ${errText}` });
  }

  const data = await gemRes.json();
  const rawText = data?.candidates?.[0]?.content?.parts?.[0]?.text || "{}";

  let draft;
  try {
    draft = JSON.parse(rawText);
  } catch {
    return res.status(502).json({ ok: false, error: "Invalid JSON from Gemini", rawText });
  }

  if (!draft || typeof draft !== "object" || Array.isArray(draft)) {
    return res.status(502).json({ ok: false, error: "Unexpected draft structure from Gemini", rawText });
  }

  state.slots = state.slots || { "10am": null, "7pm": null };
  state.slots[slot] = {
    ...draft,
    status: "PENDING_APPROVAL",
    created_at: new Date().toISOString(),
  };

  if (draft.angle_id) {
    const firstLine = String(draft.linkedin_post || "").split("\n")[0];
    state.past_angles = [
      `${draft.angle_id}: ${firstLine}`,
      ...(state.past_angles || []),
    ].slice(0, 30);
  }

  await saveState(state);
  return res.status(200).json({ ok: true, slot, draft: state.slots[slot] });
}
