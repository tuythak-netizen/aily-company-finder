import { getState } from "../../lib/linkedinStore";
import { getPosts } from "../../lib/linkedinMetrics";

export default async function handler(req, res) {
  const secret = req.query.secret || req.headers["x-cron-secret"];
  if (!process.env.CRON_SECRET || secret !== process.env.CRON_SECRET) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  const state = await getState();
  const posts = await getPosts();

  return res.status(200).json({
    ok: true,
    token_status: state.token_status || (process.env.LINKEDIN_ACCESS_TOKEN ? "ACTIVE" : "MISSING"),
    slots: state.slots || { "10am": null, "7pm": null },
    posts,
    sunday_proposal: state.sunday_proposal || null,
  });
}
