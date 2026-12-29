import { updatePostMetrics } from "../../../lib/linkedinMetrics";

export default async function handler(req, res) {
  if (req.method !== "POST") return res.status(405).json({ ok: false });

  const secret = req.headers["x-cron-secret"] || req.body?.secret;
  if (secret !== process.env.CRON_SECRET) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }

  const { id, views, likes, comments, note } = req.body || {};
  if (!id) return res.status(400).json({ ok: false, error: "Post id required" });

  const list = await updatePostMetrics(id, {
    views: views === "" || views === undefined ? null : Number(views),
    likes: Number(likes || 0),
    comments: Number(comments || 0),
    note: note || "",
  });

  return res.status(200).json({ ok: true, posts: list.slice(0, 12) });
}
