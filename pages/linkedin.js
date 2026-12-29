import { useState, useEffect } from "react";
import LinkedInAgentTab from "../components/LinkedInAgentTab";

export default function LinkedInPage() {
  const [secret, setSecret] = useState("");
  const [savedSecret, setSavedSecret] = useState("");

  useEffect(() => {
    const stored = localStorage.getItem("orvexa_cron_secret");
    if (stored) {
      setSecret(stored);
      setSavedSecret(stored);
    }
  }, []);

  function handleSave(e) {
    e.preventDefault();
    localStorage.setItem("orvexa_cron_secret", secret.trim());
    setSavedSecret(secret.trim());
  }

  return (
    <div className="min-h-screen bg-slate-100 p-6">
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="bg-white border rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-bold">Orvexa LinkedIn Control Panel</h1>
            <p className="text-xs text-slate-500">
              Main Company Finder se bilkul alag — yahan se drafts approve aur Sunday review karein.
            </p>
          </div>
          <a
            href="/"
            className="text-xs px-3 py-1.5 rounded border bg-slate-50 hover:bg-slate-100"
          >
            ← Back to Company Finder
          </a>
        </div>

        <form onSubmit={handleSave} className="bg-white border rounded-xl p-4 flex gap-2">
          <input
            type="password"
            placeholder="Apna CRON_SECRET daalein..."
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
            className="flex-1 border rounded px-3 py-2 text-sm"
          />
          <button
            type="submit"
            className="px-4 py-2 rounded bg-black text-white text-sm"
          >
            Unlock
          </button>
        </form>

        {savedSecret ? (
          <LinkedInAgentTab cronSecret={savedSecret} />
        ) : (
          <div className="text-sm text-slate-500 text-center py-6">
            Dashboard kholne ke liye upar apna <b>CRON_SECRET</b> daalkar Unlock dabayein.
          </div>
        )}
      </div>
    </div>
  );
}
