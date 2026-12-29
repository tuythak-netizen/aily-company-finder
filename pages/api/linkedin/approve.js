import { getState, saveState, getLinkedInToken } from "../../../lib/linkedinStore";
import { recordPostedItem } from "../../../lib/linkedinMetrics";

async function publishToLinkedIn(accessToken, authorUrn, text) {
  const res = await fetch("https://api.linkedin.com/v2/ugcPosts", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
      "X-Restli-Protocol-Version": "2.0.0",
    },
    body: JSON.stringify({
      author: authorUrn,
      lifecycleState: "PUBLISHED",
      specificContent: {
        "com.linkedin.ugc.ShareContent": {
          shareCommentary: { text },
          shareMediaCategory: "NONE",
        },
      },
      visibility: {
        "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
      },
    }),
  });
  const body = await res.text();
  return { status: res.status, body };
}

export default async function handler(req, res) {
  if (req.method !== "POST") return res.status(405).json({ ok: false });

  const secret = req.headers["x-cron-secret"] || req.body?.secret;
  if (secret !== process.env.CRON_SECRET) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  const slot = req.body?.slot === "7pm" ? "7pm" : "10am";
  const state = await getState();
  const draft = state.slots?.[slot];

  if (!draft || !draft.linkedin_post) {
    return res.status(404).json({ ok: false, error: "No draft in this slot" });
  }

  const token = await getLinkedInToken();
  const authorUrn = process.env.LINKEDIN_PERSON_URN;

  const result = await publishToLinkedIn(token, authorUrn, draft.linkedin_post);

  if (result.status === 401 || result.status === 403) {
    state.token_status = "EXPIRED_PAUSED";
    const alreadyQueued = (state.resume_queue || []).some((q) => q.slot === slot);
    if (!alreadyQueued) {
      state.resume_queue = [...(state.resume_queue || []), { slot, draft }];
    }
    await saveState(state);
    return res.status(401).json({
      ok: false,
      code: "TOKEN_EXPIRED",
      message: "Token समाप्त हो गया है — ड्राफ्ट सुरक्षित है, नया टोकन डालें।",
    });
  }

  if (result.status < 200 || result.status >= 300) {
    return res.status(502).json({ ok: false, error: result.body });
  }

  let urn = "";
  try {
    urn = JSON.parse(result.body)?.id || "";
  } catch {}

  await recordPostedItem({
    urn,
    slot,
    angle_id: draft.angle_id,
    hook_pattern: draft.hook_pattern,
  });

  state.slots[slot] = { ...draft, status: "PUBLISHED", published_at: new Date().toISOString() };
  state.token_status = "ACTIVE";
  await saveState(state);

  return res.status(200).json({ ok: true, urn });
}
