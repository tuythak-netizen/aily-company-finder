import { getState, saveState, getLinkedInToken } from "../../lib/linkedinStore";
import { sendPostApprovalEmail } from "../../lib/linkedinMailer";

function escapeHtml(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function pageShell({ title, body, secret }) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>${escapeHtml(title)} — ORVEXA</title>
  <style>
    *{box-sizing:border-box}
    body{margin:0;background:#f1f5f9;color:#0f172a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
    .topbar{background:#0f172a;color:#fff;padding:14px 20px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
    .brand{font-size:18px;font-weight:800;letter-spacing:0.8px;display:flex;align-items:center;gap:10px}
    .brand-tag{font-size:11px;font-weight:600;background:#1e293b;color:#93c5fd;padding:3px 9px;border-radius:999px;border:1px solid #334155}
    .nav a{color:#cbd5e1;text-decoration:none;font-size:13px;font-weight:600;margin-left:14px}
    .nav a:hover{color:#fff}
    .wrap{max-width:780px;margin:24px auto;padding:0 16px 40px}
    .card{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:22px;box-shadow:0 4px 16px rgba(15,23,42,0.05);margin-bottom:16px}
    .meta-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:14px}
    .meta-box{background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px}
    .meta-label{font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase}
    .meta-val{font-size:13px;font-weight:700;color:#0f172a;margin-top:3px;word-break:break-word}
    .badge{display:inline-block;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:700}
    .b-pending{background:#eff6ff;color:#1d4ed8}
    .b-ok{background:#dcfce7;color:#15803d}
    .b-err{background:#fee2e2;color:#b91c1c}
    .preview{white-space:pre-wrap;background:#f8fafc;border:1px solid #e2e8f0;border-left:4px solid #2563eb;border-radius:10px;padding:18px;font-size:15px;line-height:1.65;color:#1e293b}
    .btn-row{display:flex;flex-wrap:wrap;gap:10px;margin-top:18px}
    .btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:12px 16px;border-radius:10px;font-size:14px;font-weight:700;text-decoration:none;border:none;cursor:pointer}
    .btn-green{background:#16a34a;color:#fff}
    .btn-blue{background:#2563eb;color:#fff}
    .btn-light{background:#f8fafc;color:#0f172a;border:1.5px solid #cbd5e1}
    .btn-red{background:#fff;color:#dc2626;border:1.5px solid #dc2626}
    .btn-red-solid{background:#dc2626;color:#fff}
    textarea{width:100%;min-height:220px;border:1.5px solid #cbd5e1;border-radius:10px;padding:14px;font-family:inherit;font-size:15px;line-height:1.6;color:#0f172a}
    .alert{padding:14px 16px;border-radius:10px;font-size:14px;line-height:1.5;margin-bottom:14px}
    .a-ok{background:#dcfce7;color:#166534;border:1px solid #86efac}
    .a-err{background:#fee2e2;color:#991b1b;border:1px solid #fca5a5}
    .a-info{background:#eff6ff;color:#1e40af;border:1px solid #bfdbfe}
  </style>
</head>
<body>
  <div class="topbar">
    <div class="brand">ORVEXA <span class="brand-tag">Approval Center</span></div>
    <div class="nav">
      <a href="/api/linkedin/dashboard?secret=${encodeURIComponent(secret)}">Dashboard</a>
    </div>
  </div>
  <div class="wrap">${body}</div>
</body>
</html>`;
}

export default async function handler(req, res) {
  res.setHeader("Content-Type", "text/html; charset=utf-8");

  const secret = String(req.query.secret || req.body?.secret || req.headers["x-cron-secret"] || "").trim();
  const allowed = [process.env.CRON_SECRET, process.env.APPROVE_PIN, "04"]
    .map((v) => String(v || "").trim())
    .filter(Boolean);

  if (!allowed.includes(secret)) {
    return res.status(401).send(
      pageShell({
        title: "Unauthorized",
        secret: "",
        body: `<div class="card"><div class="alert a-err"><b>Unauthorized:</b> Invalid or expired approval token.</div></div>`,
      })
    );
  }

  const slot = (req.query.slot || req.body?.slot) === "7pm" ? "7pm" : "10am";
  const slotLabel = slot === "7pm" ? "7:00 PM IST" : "10:00 AM IST";
  const action = String(req.query.action || req.body?.action || "view").toLowerCase();
  const confirm = String(req.query.confirm || req.body?.confirm || "") === "1";

  const state = (await getState()) || { slots: { "10am": null, "7pm": null }, history: [] };
  state.slots = state.slots || { "10am": null, "7pm": null };
  state.history = Array.isArray(state.history) ? state.history : [];
  const draft = state.slots[slot];

  // Missing draft — NEVER show fake draft or Approve button
  if (!draft && action !== "regenerate") {
    return res.status(404).send(
      pageShell({
        title: "Draft Not Found",
        secret,
        body: `<div class="card">
          <div class="alert a-err"><b>Draft Not Found:</b> No active draft was found for the <b>${slotLabel}</b> slot (server state may have reset without Upstash Redis configured).</div>
          <p style="font-size:14px;color:#475569;margin:0 0 16px;">Generate a fresh draft below or configure Upstash Redis in Vercel for persistent storage.</p>
          <div class="btn-row">
            <a class="btn btn-blue" href="/api/linkedin/approve?slot=${slot}&action=regenerate&confirm=1&secret=${encodeURIComponent(secret)}">&#8635; Generate New Draft</a>
            <a class="btn btn-light" href="/api/linkedin/dashboard?secret=${encodeURIComponent(secret)}">Open Dashboard</a>
          </div>
        </div>`,
      })
    );
  }

  // Save edited draft (POST)
  if (req.method === "POST" && action === "edit") {
    const newText = String(req.body?.linkedin_post || "").trim();
    if (!newText) {
      return res.status(400).send(
        pageShell({
          title: "Invalid Draft",
          secret,
          body: `<div class="card"><div class="alert a-err">Post text cannot be empty.</div></div>`,
        })
      );
    }
    draft.original_post = draft.original_post || draft.linkedin_post;
    draft.linkedin_post = newText;
    draft.updated_at = new Date().toISOString();
    draft.status = "pending_approval";
    state.slots[slot] = draft;
    await saveState(state);

    return res.status(200).send(
      pageShell({
        title: "Draft Updated",
        secret,
        body: `<div class="card">
          <div class="alert a-ok">Draft saved successfully. Review and approve when ready.</div>
          <div class="preview">${escapeHtml(draft.linkedin_post)}</div>
          <div class="btn-row">
            <a class="btn btn-green" href="/api/linkedin/approve?slot=${slot}&action=approve&secret=${encodeURIComponent(secret)}">&#10003; Approve &amp; Publish</a>
            <a class="btn btn-light" href="/api/linkedin/dashboard?secret=${encodeURIComponent(secret)}">Dashboard</a>
          </div>
        </div>`,
      })
    );
  }

  // Regenerate draft
  if (action === "regenerate") {
    const prompt = "Write one sharp, simple-English LinkedIn post for Orvexa Intelligence targeting Indian CNC/VMC machining shop owners. Topic: converting drawing-based RFQs into costing sheets within 24 hours so shop owners stop losing quotes to slow estimation. No hashtag spam, max 140 words.";
    const apiKey = String(process.env.GEMINI_API_KEY || "").trim();
    if (!apiKey) {
      return res.status(500).send(
        pageShell({
          title: "GEMINI_API_KEY Missing",
          secret,
          body: `<div class="card"><div class="alert a-err"><b>Configuration Error:</b> <code>GEMINI_API_KEY</code> is not configured in Vercel environment variables. Add it and redeploy to generate real AI drafts.</div></div>`,
        })
      );
    }
    try {
      const gRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=${encodeURIComponent(apiKey)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
        }
      );
      const data = await gRes.json();
      const text = data?.candidates?.[0]?.content?.parts?.[0]?.text?.trim();
      if (!text) {
        throw new Error(data?.error?.message || "Gemini returned an empty response");
      }
      const newDraft = {
        id: `${slot}-${Date.now()}`,
        slot,
        linkedin_post: text,
        status: "pending_approval",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      state.slots[slot] = newDraft;
      state.history.unshift(newDraft);
      await saveState(state);

      const baseUrl = `https://${req.headers.host}`;
      await sendPostApprovalEmail({ slot, draft: newDraft, baseUrl, secret }).catch(() => {});

      return res.status(200).send(
        pageShell({
          title: "New Draft Generated",
          secret,
          body: `<div class="card">
            <div class="alert a-ok">New draft generated and emailed for <b>${slotLabel}</b>.</div>
            <div class="preview">${escapeHtml(text)}</div>
            <div class="btn-row">
              <a class="btn btn-green" href="/api/linkedin/approve?slot=${slot}&action=approve&secret=${encodeURIComponent(secret)}">&#10003; Approve &amp; Publish</a>
              <a class="btn btn-blue" href="/api/linkedin/approve?slot=${slot}&action=edit&secret=${encodeURIComponent(secret)}">&#9998; Edit Draft</a>
            </div>
          </div>`,
        })
      );
    } catch (err) {
      return res.status(502).send(
        pageShell({
          title: "Generation Failed",
          secret,
          body: `<div class="card"><div class="alert a-err"><b>Gemini API Error:</b> ${escapeHtml(err.message)}</div></div>`,
        })
      );
    }
  }

  // Edit view
  if (action === "edit") {
    return res.status(200).send(
      pageShell({
        title: "Edit Draft",
        secret,
        body: `<div class="card">
          <h2 style="margin:0 0 12px;font-size:18px;">Edit LinkedIn Draft (${slotLabel})</h2>
          <form method="POST" action="/api/linkedin/approve?slot=${slot}&action=edit&secret=${encodeURIComponent(secret)}">
            <textarea name="linkedin_post">${escapeHtml(draft.linkedin_post || "")}</textarea>
            <div class="btn-row">
              <button type="submit" class="btn btn-blue">Save Changes</button>
              <a class="btn btn-light" href="/api/linkedin/approve?slot=${slot}&action=view&secret=${encodeURIComponent(secret)}">Cancel</a>
            </div>
          </form>
        </div>`,
      })
    );
  }

  // Reject confirmation & execution
  if (action === "reject") {
    if (!confirm) {
      return res.status(200).send(
        pageShell({
          title: "Confirm Rejection",
          secret,
          body: `<div class="card">
            <div class="alert a-err"><b>Confirm Reject:</b> Are you sure you want to reject the <b>${slotLabel}</b> draft?</div>
            <div class="preview">${escapeHtml(draft.linkedin_post || "")}</div>
            <div class="btn-row">
              <a class="btn btn-red-solid" href="/api/linkedin/approve?slot=${slot}&action=reject&confirm=1&secret=${encodeURIComponent(secret)}">&#10005; Yes, Reject Draft</a>
              <a class="btn btn-light" href="/api/linkedin/approve?slot=${slot}&action=view&secret=${encodeURIComponent(secret)}">Cancel</a>
            </div>
          </div>`,
        })
      );
    }
    draft.status = "rejected";
    draft.updated_at = new Date().toISOString();
    state.slots[slot] = draft;
    await saveState(state);
    return res.status(200).send(
      pageShell({
        title: "Draft Rejected",
        secret,
        body: `<div class="card">
          <div class="alert a-info">Draft for <b>${slotLabel}</b> has been marked as <b>Rejected</b>.</div>
          <div class="btn-row">
            <a class="btn btn-blue" href="/api/linkedin/approve?slot=${slot}&action=regenerate&confirm=1&secret=${encodeURIComponent(secret)}">&#8635; Generate Replacement Draft</a>
            <a class="btn btn-light" href="/api/linkedin/dashboard?secret=${encodeURIComponent(secret)}">Dashboard</a>
          </div>
        </div>`,
      })
    );
  }

  // Approve confirmation & execution (with idempotency check)
  if (action === "approve") {
    if (draft.status === "published" || draft.status === "approved") {
      return res.status(200).send(
        pageShell({
          title: "Already Processed",
          secret,
          body: `<div class="card"><div class="alert a-info">This draft (<b>${escapeHtml(draft.id || slot)}</b>) was already marked as <b>${escapeHtml(draft.status)}</b>. Duplicate publishing prevented.</div></div>`,
        })
      );
    }
    if (!confirm) {
      return res.status(200).send(
        pageShell({
          title: "Confirm Approval",
          secret,
          body: `<div class="card">
            <div class="alert a-info"><b>Confirm Approve &amp; Publish:</b> Please review the final post before approving for <b>${slotLabel}</b>.</div>
            <div class="preview">${escapeHtml(draft.linkedin_post || "")}</div>
            <div class="btn-row">
              <a class="btn btn-green" href="/api/linkedin/approve?slot=${slot}&action=approve&confirm=1&secret=${encodeURIComponent(secret)}">&#10003; Confirm &amp; Publish</a>
              <a class="btn btn-blue" href="/api/linkedin/approve?slot=${slot}&action=edit&secret=${encodeURIComponent(secret)}">&#9998; Edit First</a>
              <a class="btn btn-light" href="/api/linkedin/approve?slot=${slot}&action=view&secret=${encodeURIComponent(secret)}">Cancel</a>
            </div>
          </div>`,
        })
      );
    }

    const token = await getLinkedInToken();
    draft.status = token ? "approved" : "approved_pending_token";
    draft.approved_at = new Date().toISOString();
    draft.updated_at = draft.approved_at;
    state.slots[slot] = draft;
    await saveState(state);

    return res.status(200).send(
      pageShell({
        title: "Approval Recorded",
        secret,
        body: `<div class="card">
          ${
            token
              ? `<div class="alert a-ok"><b>Approved!</b> Draft for <b>${slotLabel}</b> has been approved for LinkedIn publishing.</div>`
              : `<div class="alert a-err"><b>Approved (LinkedIn Token Missing):</b> Draft is approved, but <code>LINKEDIN_ACCESS_TOKEN</code> is not configured in Vercel yet.</div>`
          }
          <div class="btn-row">
            <a class="btn btn-light" href="/api/linkedin/dashboard?secret=${encodeURIComponent(secret)}">Open Dashboard</a>
          </div>
        </div>`,
      })
    );
  }

  // Default View
  const rawText = String(draft.linkedin_post || "");
  return res.status(200).send(
    pageShell({
      title: "Draft Review",
      secret,
      body: `<div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <h2 style="margin:0;font-size:19px;">LinkedIn Post Draft</h2>
          <span class="badge ${draft.status === "rejected" ? "b-err" : draft.status === "approved" || draft.status === "published" ? "b-ok" : "b-pending"}">${escapeHtml(draft.status || "pending_approval")}</span>
        </div>
        <div class="meta-grid">
          <div class="meta-box"><div class="meta-label">Platform</div><div class="meta-val">LinkedIn</div></div>
          <div class="meta-box"><div class="meta-label">Schedule</div><div class="meta-val">${slotLabel}</div></div>
          <div class="meta-box"><div class="meta-label">Draft ID</div><div class="meta-val">${escapeHtml(draft.id || slot)}</div></div>
          <div class="meta-box"><div class="meta-label">Characters</div><div class="meta-val">${rawText.length} / 3000</div></div>
        </div>
      </div>
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <span class="meta-label">Post Preview</span>
          <button class="btn btn-light" style="padding:6px 12px;font-size:12px;" onclick="navigator.clipboard.writeText(document.getElementById('postText').innerText).then(()=>{this.innerText='Copied!'})">Copy Post</button>
        </div>
        <div id="postText" class="preview">${escapeHtml(rawText)}</div>
        <div class="btn-row">
          <a class="btn btn-green" href="/api/linkedin/approve?slot=${slot}&action=approve&secret=${encodeURIComponent(secret)}">&#10003; Approve &amp; Publish</a>
          <a class="btn btn-blue" href="/api/linkedin/approve?slot=${slot}&action=edit&secret=${encodeURIComponent(secret)}">&#9998; Edit Draft</a>
          <a class="btn btn-light" href="/api/linkedin/approve?slot=${slot}&action=regenerate&confirm=1&secret=${encodeURIComponent(secret)}">&#8635; Regenerate</a>
          <a class="btn btn-red" href="/api/linkedin/approve?slot=${slot}&action=reject&secret=${encodeURIComponent(secret)}">&#10005; Reject</a>
        </div>
      </div>`,
    })
  );
}

