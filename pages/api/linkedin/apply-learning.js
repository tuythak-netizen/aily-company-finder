import { getLearningProposal, applyLearnedRules } from "../../../lib/linkedinMetrics";

export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(405).json({ ok: false, error: "Method not allowed" });
  }

  const secret = req.headers["x-cron-secret"] || req.body?.secret;
  if (secret !== process.env.CRON_SECRET) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  const proposal = await getLearningProposal();
  if (!proposal || proposal.status !== "PENDING_APPROVAL") {
    return res.status(404).json({ ok: false, error: "No pending learning proposal" });
  }

  const rules = await applyLearnedRules(proposal.proposed_rules || []);
  return res.status(200).json({ ok: true, applied_rules: rules });
}
