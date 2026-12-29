const URL = process.env.UPSTASH_REDIS_REST_URL;
const TOKEN = process.env.UPSTASH_REDIS_REST_TOKEN;
const LOG_KEY = "aily:linkedin:post_log";
const PROPOSAL_KEY = "aily:linkedin:learning_proposal";
const RULES_KEY = "aily:linkedin:learned_rules";

async function redisCmd(command) {
  const res = await fetch(`${URL}/${command.map(encodeURIComponent).join("/")}`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Upstash error: ${res.status}`);
  const data = await res.json();
  return data.result;
}

export async function recordPostedItem(entry) {
  const raw = await redisCmd(["GET", LOG_KEY]);
  const list = raw ? JSON.parse(raw) : [];
  list.unshift({
    id: entry.urn || String(Date.now()),
    slot: entry.slot,
    angle_id: entry.angle_id,
    hook_pattern: entry.hook_pattern,
    posted_at: new Date().toISOString(),
    views: null,
    likes: 0,
    comments: 0,
    note: "",
  });
  await redisCmd(["SET", LOG_KEY, JSON.stringify(list.slice(0, 100))]);
}

export async function updatePostMetrics(id, metrics) {
  const raw = await redisCmd(["GET", LOG_KEY]);
  const list = raw ? JSON.parse(raw) : [];
  const updated = list.map((item) =>
    item.id === id ? { ...item, ...metrics, updated_at: new Date().toISOString() } : item
  );
  await redisCmd(["SET", LOG_KEY, JSON.stringify(updated)]);
  return updated;
}

export async function getPostLog() {
  const raw = await redisCmd(["GET", LOG_KEY]);
  return raw ? JSON.parse(raw) : [];
}

export async function saveLearningProposal(proposal) {
  await redisCmd(["SET", PROPOSAL_KEY, JSON.stringify(proposal)]);
}

export async function getLearningProposal() {
  const raw = await redisCmd(["GET", PROPOSAL_KEY]);
  return raw ? JSON.parse(raw) : null;
}

export async function getLearnedRules() {
  const raw = await redisCmd(["GET", RULES_KEY]);
  return raw ? JSON.parse(raw) : [];
}

export async function applyLearnedRules(newRules) {
  const existing = await getLearnedRules();
  const merged = [...newRules, ...existing].slice(0, 15);
  await redisCmd(["SET", RULES_KEY, JSON.stringify(merged)]);
  await redisCmd(["DEL", PROPOSAL_KEY]);
  return merged;
}
