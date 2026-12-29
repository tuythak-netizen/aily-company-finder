const URL = process.env.UPSTASH_REDIS_REST_URL;
const TOKEN = process.env.UPSTASH_REDIS_REST_TOKEN;
const STATE_KEY = "aily:linkedin:state";
const LI_TOKEN_KEY = "aily:linkedin:access_token";

async function redisCmd(command) {
  const res = await fetch(`${URL}/${command.map(encodeURIComponent).join("/")}`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Upstash error: ${res.status}`);
  const data = await res.json();
  return data.result;
}

const DEFAULT_STATE = {
  token_status: "ACTIVE", // "ACTIVE" | "EXPIRED_PAUSED"
  slots: {
    "10am": null,
    "7pm": null,
  },
  resume_queue: [],
  past_angles: [],
};

export async function getState() {
  const raw = await redisCmd(["GET", STATE_KEY]);
  return raw ? JSON.parse(raw) : { ...DEFAULT_STATE };
}

export async function saveState(state) {
  await redisCmd(["SET", STATE_KEY, JSON.stringify(state)]);
}

export async function getLinkedInToken() {
  const runtime = await redisCmd(["GET", LI_TOKEN_KEY]);
  return runtime || process.env.LINKEDIN_ACCESS_TOKEN;
}

export async function setLinkedInToken(newToken) {
  await redisCmd(["SET", LI_TOKEN_KEY, newToken.trim()]);
}
