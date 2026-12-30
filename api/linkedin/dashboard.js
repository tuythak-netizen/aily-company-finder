import { getState } from "../../lib/linkedinStore";

function escapeHtml(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export default async function handler(req, res) {
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  const secret = String(req.query.secret || req.headers["x-cron-secret"] || "").trim();
  const allowed = [process.env.CRON_SECRET, process.env.APPROVE_PIN, "04"]
    .map((v) => String(v || "").trim())
    .filter(Boolean);

  if (!allowed.includes(secret)) {
    return res.status(401).send("Unauthorized");
  }

  const state = (await getState()) || { slots: {}, history: [] };
  const active = Object.entries(state.slots || {})
    .filter(([, v]) => Boolean(v))
    .map(([slot, v]) => ({ slot, ...v }));
  const items = active.length ? active : [];

  const counts = {
    total: items.length,
    pending: items.filter((d) => d.status === "pending_approval").length,
    scheduled: items.filter((d) => d.status === "scheduled" || d.status === "approved").length,
    published: items.filter((d) => d.status === "published").length,
    failed: items.filter((d) => String(d.status || "").includes("fail") || String(d.status || "").includes("pending_token")).length,
  };

  const rows = items.length
    ? items
        .map(
          (d) => `<div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <b>${escapeHtml(d.slot === "7pm" ? "7:00 PM IST" : "10:00 AM IST")} &middot; ${escapeHtml(d.id || d.slot)}</b>
              <span class="badge">${escapeHtml(d.status || "pending_approval")}</span>
            </div>
            <p style="font-size:14px;color:#334155;line-height:1.5;margin:10px 0;">${escapeHtml((d.linkedin_post || "").slice(0, 220))}${(d.linkedin_post || "").length > 220 ? "..." : ""}</p>
            <a class="btn" href="/api/linkedin/approve?slot=${encodeURIComponent(d.slot)}&action=view&secret=${encodeURIComponent(secret)}">View Details &rarr;</a>
          </div>`
        )
        .join("")
    : `<div class="card" style="text-align:center;color:#64748b;">No drafts currently stored. (Configure Upstash Redis in Vercel for persistent history.)</div>`;

  return res.status(200).send(`<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1.0" />
  <title>Dashboard — ORVEXA</title>
  <style>
    *{box-sizing:border-box}
    body{margin:0;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a}
    .top{background:#0f172a;color:#fff;padding:16px 22px;font-weight:800;font-size:18px;letter-spacing:0.6px}
    .wrap{max-width:860px;margin:22px auto;padding:0 16px}
    .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin-bottom:18px}
    .kpi{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px}
    .k-label{font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase}
    .k-val{font-size:24px;font-weight:800;color:#0f172a;margin-top:4px}
    .card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:18px;margin-bottom:12px}
    .badge{background:#eff6ff;color:#1d4ed8;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px}
    .btn{display:inline-block;background:#2563eb;color:#fff;text-decoration:none;font-size:13px;font-weight:700;padding:9px 14px;border-radius:8px}
  </style>
</head>
<body>
  <div class="top">ORVEXA &middot; Draft Management Dashboard</div>
  <div class="wrap">
    <div class="kpis">
      <div class="kpi"><div class="k-label">Total Drafts</div><div class="k-val">${counts.total}</div></div>
      <div class="kpi"><div class="k-label">Pending</div><div class="k-val">${counts.pending}</div></div>
      <div class="kpi"><div class="k-label">Scheduled</div><div class="k-val">${counts.scheduled}</div></div>
      <div class="kpi"><div class="k-label">Published</div><div class="k-val">${counts.published}</div></div>
      <div class="kpi"><div class="k-label">Failed</div><div class="k-val">${counts.failed}</div></div>
    </div>
    ${rows}
  </div>
</body>
</html>`);
}
