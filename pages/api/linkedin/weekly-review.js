import { getPostLog, saveLearningProposal } from "../../../lib/linkedinMetrics";

export default async function handler(req, res) {
  const secret = req.query.secret || req.headers["x-cron-secret"];
  if (secret !== process.env.CRON_SECRET) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  const log = await getPostLog();
  const last7Days = log.slice(0, 14);

  const reviewPrompt = `You are a B2B LinkedIn growth analyst for Orvexa Intelligence (Indian CNC/VMC/fabrication RFQ costing).
Analyze these recent posts and their performance (null views means views were not logged yet):
${JSON.stringify(last7Days, null, 2)}

Identify why low-view/underperforming posts likely missed (weak first line, too generic, missing shop-floor proof, wrong CTA, or missing metric log).
Return ONLY valid JSON:
{
  "summary": "short diagnosis",
  "low_view_causes": ["cause 1", "cause 2"],
  "proposed_rules": ["concrete rule 1", "concrete rule 2", "concrete rule 3"]
}`;

  const gemUrl = `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${process.env.GEMINI_API_KEY}`;
  const gemRes = await fetch(gemUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      contents: [{ parts: [{ text: reviewPrompt }] }],
      generationConfig: { responseMimeType: "application/json" },
    }),
  });

  if (!gemRes.ok) {
    return res.status(502).json({ ok: false, error: "Gemini review failed" });
  }

  const data = await gemRes.json();
  const parsed = JSON.parse(data.candidates?.[0]?.content?.parts?.[0]?.text || "{}");

  const proposal = {
    status: "PENDING_APPROVAL",
    created_at: new Date().toISOString(),
    ...parsed,
  };

  await saveLearningProposal(proposal);
  return res.status(200).json({ ok: true, proposal });
}
