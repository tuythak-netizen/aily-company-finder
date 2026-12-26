import json
import pathlib

root = pathlib.Path(".")
contract_path = root / "config" / "agent_contracts.json"
raw = contract_path.read_text(encoding="utf-8").replace("\u00e2\u201a\u00b9", "\u20b9")
json.loads(raw)

contract_path.write_text(raw, encoding="utf-8")
(root / "public" / "agent_contracts.json").write_text(raw, encoding="utf-8")

index_path = root / "public" / "index.html"
html = index_path.read_text(encoding="utf-8")

panel = """  <section id="orvexa-command-center" style="margin:12px 0 18px;padding:12px 14px;border:1px solid rgba(148,163,184,.35);border-radius:10px;background:rgba(15,23,42,.04);">
    <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:center;margin-bottom:8px;">
      <strong>AI Command Center (5 Agents)</strong>
      <span id="occ-locks" style="font-size:12px;opacity:.85;">DRAFT_ONLY_SAFE · Approval Gate ON</span>
    </div>
    <div id="occ-agents" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px;font-size:12px;"></div>
    <script>
      (async function () {
        const fallback = [
          ["sellbird_sales", "Sellbird Sales", "Drafts & follow-up queue"],
          ["linkedin", "LinkedIn", "<300-char notes & DMs"],
          ["geo_seo", "GEO SEO", "Visibility briefs"],
          ["claude_ads", "Claude Ads", "Ad concepts (no spend)"],
          ["claude_seo", "Claude SEO", "Audits & outlines"]
        ];
        const target = document.getElementById("occ-agents");
        const locksEl = document.getElementById("occ-locks");
        if (!target) return;
        try {
          const res = await fetch(`./agent_contracts.json?t=${Date.now()}`);
          if (!res.ok) throw new Error("no contract");
          const data = await res.json();
          const gl = data.global_locks || {};
          if (locksEl) {
            locksEl.textContent = `Send:${gl.can_send_external} · Publish:${gl.can_publish_external} · Spend:${gl.can_spend_money} · Approval:${gl.require_human_approval}`;
          }
          const entries = Object.entries(data.agents || {});
          target.innerHTML = entries.map(([k, v]) =>
            `<div style="padding:8px 10px;border:1px solid rgba(148,163,184,.25);border-radius:8px;">
              <div style="font-weight:600;">${k.replaceAll("_"," ")}</div>
              <div style="opacity:.8;margin-top:2px;">${v.role || ""}</div>
            </div>`
          ).join("");
        } catch (_) {
          target.innerHTML = fallback.map(([k, title, role]) =>
            `<div style="padding:8px 10px;border:1px solid rgba(148,163,184,.25);border-radius:8px;">
              <div style="font-weight:600;">${title}</div>
              <div style="opacity:.8;margin-top:2px;">${role}</div>
            </div>`
          ).join("");
        }
      })();
    </script>
  </section>"""

if 'id="orvexa-command-center"' not in html:
    target = '<main class="wrap">'
    if target not in html:
        raise RuntimeError("Missing <main class=\"wrap\"> in public/index.html")
    html = html.replace(target, target + "\n" + panel, 1)
    index_path.write_text(html, encoding="utf-8")

print("PATCH OK")
