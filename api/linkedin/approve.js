import { getState, saveState, getLinkedInToken } from "../../lib/linkedinStore";
import { sendPostApprovalEmail } from "../../lib/linkedinMailer";

function renderHtml(title, message, ok = true) {
  const accent = ok ? "#16a34a" : "#dc2626";
  return `<!DOCTYPE html>
<html>
<head><meta charset="utf-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" /><title>${title}</title></head>
<body style="margin:0;padding:24px;background:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  <div style="max-width:520px;margin:40px auto;background:#fff;border-radius:14px;overflow:hidden;border:1px solid #e5e7eb;box-shadow:0 4px 14px rgba(0,0,0,0.06);">
    <div style="background:#0f172a;color:#fff;padding:18px 22px;font-weight:700;font-size:17px;">Orvexa Intelligence</div>
    <div style="padding:24px;">
      <div style="font-size:18px;font-weight:700;color:${accent};margin-bottom:10px;">${title}</div>
      <div style="font-size:15px;line-height:1.6;color:#1e293b;">${message}</div>
    </div>
  </div>
</body>
</html>`;
}

export default async function handler(req, res) {
  const secret = String(req.query.secret || req.headers["x-cron-secret"] || "").trim();
  const allowed = [process.env.CRON_SECRET, process.env.APPROVE_PIN, "04"]
    .map((v) => String(v || "").trim())
    .filter(Boolean);

  if (!allowed.includes(secret)) {
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    return res.status(401).send(renderHtml("Unauthorized", "Invalid approval secret.", false));
  }

  const slot = req.query.slot === "7pm" ? "7pm" : "10am";
  const action = req.query.action === "reject" ? "reject" : "approve";

  const state = (await getState()) || { slots: { "10am": null, "7pm": null } };
  state.slots = state.slots || { "10am": null, "7pm": null };
  const draft = state.slots[slot];

  if (!draft) {
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    return res.status(404).send(renderHtml("Draft Not Found", `No pending draft found for the <b>${slot}</b> slot.`, false));
  }

  if (action === "reject") {
    const prompt = `Write one sharp, simple-English LinkedIn post for Orvexa Intelligence targeting Indian CNC/VMC machining shop owners. Topic: converting drawing-based RFQs into costing sheets within 24 hours so shop owners stop losing quotes to slow estimation. No hashtag spam, no fluff, max 140 words.`;
    let linkedin_post = draft.linkedin_post;
    if (process.env.GEMINI_API_KEY) {
      const geminiRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${process.env.GEMINI_API_KEY}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
        }
      );
      const data = await geminiRes.json();
      linkedin_post = data?.candidates?.[0]?.content?.parts?.[0]?.text?.trim() || linkedin_post;
    }

    state.slots[slot] = {
      linkedin_post,
      status: "pending_approval",
      created_at: new Date().toISOString(),
    };
    await saveState(state);

    const baseUrl = `https://${req.headers.host}`;
    await sendPostApprovalEmail({ slot, draft: state.slots[slot], baseUrl, secret }).catch(() => {});

    res.setHeader("Content-Type", "text/html; charset=utf-8");
    return res.status(200).send(renderHtml("Regenerated", `Draft rejected and regenerated for <b>${slot}</b>. Check your Gmail for the new approval email.`));
  }

  // Approve flow
  const token = await getLinkedInToken();
  if (!token) {
    draft.status = "approved_pending_token";
    state.slots[slot] = draft;
    await saveState(state);

    res.setHeader("Content-Type", "text/html; charset=utf-8");
    return res.status(200).send(
      renderHtml(
        "Approved (Token Missing)",
        `Draft for <b>${slot}</b> is marked approved, but <code>LINKEDIN_ACCESS_TOKEN</code> is not set in Vercel yet so auto-publish could not run.`,
        false
      )
    );
  }

  draft.status = "approved";
  draft.approved_at = new Date().toISOString();
  state.slots[slot] = draft;
  await saveState(state);

  res.setHeader("Content-Type", "text/html; charset=utf-8");
  return res.status(200).send(renderHtml("Approved", `Draft for <b>${slot}</b> has been approved.`));
}
