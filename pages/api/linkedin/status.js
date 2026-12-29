import { getState, getLinkedInToken } from "../../../lib/linkedinStore";
import { getPostLog, getLearningProposal, getLearnedRules } from "../../../lib/linkedinMetrics";

export default async function handler(req, res) {
  const secret = req.query.secret || req.headers["x-cron-secret"];
  if (secret !== process.env.CRON_SECRET) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  const [state, token, posts, proposal, rules] = await Promise.all([
    getState(),
    getLinkedInToken(),
    getPostLog(),
    getLearningProposal(),
    getLearnedRules(),
  ]);

  return res.status(200).json({
    ok: true,
    has_token: Boolean(token),
    token_status: state.token_status,
    slots: state.slots,
    resume_queue: state.resume_queue || [],
    posts: posts.slice(0, 12),
    sunday_proposal: proposal,
    learned_rules: rules,
  });
}
