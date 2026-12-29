import { useEffect, useState } from "react";

export default function LinkedInAgentTab({ cronSecret }) {
  const [data, setData] = useState(null);
  const [tokenInput, setTokenInput] = useState("");
  const [edits, setEdits] = useState({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const headers = {
    "Content-Type": "application/json",
    "x-cron-secret": cronSecret,
  };

  async function load() {
    if (!cronSecret) return;
    const res = await fetch(`/api/linkedin/status?secret=${encodeURIComponent(cronSecret)}`);
    const json = await res.json();
    if (json.ok) {
      setData(json);
      const map = {};
      for (const p of json.posts || []) {
        map[p.id] = { views: p.views ?? "", likes: p.likes ?? 0, comments: p.comments ?? 0 };
      }
      setEdits(map);
    }
  }

  useEffect(() => {
    load();
  }, [cronSecret]);

  async function runAction(url, body = {}) {
    setBusy(true);
    setMsg("");
    try {
      const res = await fetch(url, { method: "POST", headers, body: JSON.stringify(body) });
      const json = await res.json();
      setMsg(json.message || (json.ok ? "Done" : json.error || "Failed"));
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function generateSlot(slot) {
    setBusy(true);
    setMsg("");
    try {
      const res = await fetch(
        `/api/linkedin/generate?slot=${slot}&secret=${encodeURIComponent(cronSecret)}`
      );
      const json = await res.json();
      setMsg(json.ok ? `${slot} draft ready` : json.error);
      await load();
    } finally {
      setBusy(false);
    }
  }

  if (!cronSecret) return null;
  if (!data) return <div className="p-4 border rounded">Loading LinkedIn Agent...</div>;

  const isSunday = new Date().getDay() === 0;

  return (
    <div className="space-y-6 border rounded-xl p-5 bg-white">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">Orvexa LinkedIn Agent (Isolated)</h2>
        <span className="text-xs px-2 py-1 rounded bg-slate-100">
          Token: {data.token_status}
        </span>
      </div>

      {msg && <div className="p-3 rounded bg-amber-50 border text-sm">{msg}</div>}

      {data.token_status === "EXPIRED_PAUSED" && (
        <div className="p-4 rounded border border-red-300 bg-red-50 space-y-2">
          <div className="font-semibold text-red-800">
            Token समाप्त हो गया है — ड्राफ्ट सुरक्षित हैं, नया टोकन डालें।
          </div>
          <div className="flex gap-2">
            <input
              className="flex-1 border rounded px-3 py-2 text-sm"
              placeholder="Paste new LINKEDIN_ACCESS_TOKEN"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
            />
            <button
              disabled={busy}
              onClick={() => runAction("/api/linkedin/token", { token: tokenInput })}
              className="px-4 py-2 rounded bg-black text-white text-sm"
            >
              Save & Resume
            </button>
          </div>
        </div>
      )}

      {/* 10 AM & 7 PM Slots */}
      <div className="grid md:grid-cols-2 gap-4">
        {["10am", "7pm"].map((slot) => {
          const draft = data.slots?.[slot];
          return (
            <div key={slot} className="border rounded-lg p-4 space-y-3">
              <div className="flex justify-between items-center">
                <strong>{slot === "10am" ? "10:00 AM IST" : "7:00 PM IST"}</strong>
                <span className="text-xs text-slate-500">{draft?.status || "EMPTY"}</span>
              </div>
              <pre className="whitespace-pre-wrap text-xs bg-slate-50 p-3 rounded max-h-56 overflow-auto">
                {draft?.linkedin_post || "No draft yet."}
              </pre>
              <div className="flex gap-2">
                <button
                  disabled={busy || !draft?.linkedin_post}
                  onClick={() => runAction("/api/linkedin/approve", { slot })}
                  className="px-3 py-1.5 rounded bg-emerald-700 text-white text-xs"
                >
                  Approve & Post
                </button>
                <button
                  disabled={busy}
                  onClick={() => generateSlot(slot)}
                  className="px-3 py-1.5 rounded border text-xs"
                >
                  Reject & Regenerate
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {/* Sunday Review Block */}
      <div className="border rounded-lg p-4 space-y-4 bg-slate-50">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="font-semibold">Sunday Post Review & Learning Block</h3>
            <p className="text-xs text-slate-600">
              {isSunday
                ? "आज संडे है — हर पोस्ट के Views और Likes भरें, फिर Review चलाकर Approve करें।"
                : "किसी भी दिन Views/Likes भर सकते हैं; हर संडे Review proposal Approve करने पर rules अपडेट होंगे।"}
            </p>
          </div>
          <button
            disabled={busy}
            onClick={() => generateSlot("../weekly-review")}
            className="hidden"
          />
          <button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              const res = await fetch(
                `/api/linkedin/weekly-review?secret=${encodeURIComponent(cronSecret)}`
              );
              const json = await res.json();
              setMsg(json.ok ? "Sunday review ready for approval." : json.error);
              setBusy(false);
              await load();
            }}
            className="px-3 py-1.5 rounded bg-slate-900 text-white text-xs"
          >
            Run Weekly Review
          </button>
        </div>

        <div className="space-y-2">
          {(data.posts || []).map((p) => (
            <div key={p.id} className="flex flex-wrap items-center gap-2 bg-white p-2.5 rounded border text-xs">
              <span className="font-medium w-28 truncate">{p.angle_id || p.slot}</span>
              <input
                type="number"
                placeholder="Views"
                className="w-24 border rounded px-2 py-1"
                value={edits[p.id]?.views ?? ""}
                onChange={(e) =>
                  setEdits({ ...edits, [p.id]: { ...edits[p.id], views: e.target.value } })
                }
              />
              <input
                type="number"
                placeholder="Likes"
                className="w-20 border rounded px-2 py-1"
                value={edits[p.id]?.likes ?? 0}
                onChange={(e) =>
                  setEdits({ ...edits, [p.id]: { ...edits[p.id], likes: e.target.value } })
                }
              />
              <button
                disabled={busy}
                onClick={() => runAction("/api/linkedin/metrics", { id: p.id, ...edits[p.id] })}
                className="px-2.5 py-1 rounded border"
              >
                Save
              </button>
            </div>
          ))}
        </div>

        {data.sunday_proposal?.status === "PENDING_APPROVAL" && (
          <div className="p-3 rounded border border-amber-300 bg-white space-y-2">
            <div className="text-sm font-semibold">Pending Sunday Update (Approval Required)</div>
            <p className="text-xs text-slate-700">{data.sunday_proposal.summary}</p>
            <ul className="list-disc pl-5 text-xs space-y-1">
              {(data.sunday_proposal.proposed_rules || []).map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
            <button
              disabled={busy}
              onClick={() => runAction("/api/linkedin/apply-learning")}
              className="px-4 py-1.5 rounded bg-blue-700 text-white text-xs"
            >
              Approve & Apply Learning
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
