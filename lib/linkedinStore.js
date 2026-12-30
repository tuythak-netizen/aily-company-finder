const URL = process.env.UPSTASH_REDIS_REST_URL;
const TOKEN = process.env.UPSTASH_REDIS_REST_TOKEN;
const STATE_KEY = "aily:linkedin:state";
const LI_TOKEN_KEY = "aily:linkedin:access_token";

const HAS_REDIS = Boolean(URL && TOKEN);

const DEFAULT_STATE = {
  token_status: "ACTIVE", // "ACTIVE" | "EXPIRED_PAUSED"
  slots: {
    "10am": null,
    "7pm": null,
  },
  resume_queue: [],
  past_angles: [],
};

// In-memory fallback when Upstash env vars are missing
let memoryState = { ...DEFAULT_STATE };
let memoryToken = null;

async function redisCmd(command) {
  if (!HAS_REDIS) {
    return null;
  }
  const res = await fetch(`${URL}/${command.map(encodeURIComponent).join("/")}`, {
    headers: { Authorization: `Bearer ${TOKEN}` },
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Upstash error: ${res.status}`);
  const data = await res.json();
  return data.result;
}

export async function getState() {
  if (!HAS_REDIS) {
    return { ...DEFAULT_STATE, ...memoryState };
  }
  try {
    const raw = await redisCmd(["GET", STATE_KEY]);
    return raw ? JSON.parse(raw) : { ...DEFAULT_STATE };
  } catch (_) {
    return { ...DEFAULT_STATE, ...memoryState };
  }
}

export async function saveState(state) {
  memoryState = { ...state };
  if (!HAS_REDIS) return;
  try {
    await redisCmd(["SET", STATE_KEY, JSON.stringify(state)]);
  } catch (_) {
    // Keep going even if Redis write fails
  }
}

export async function getLinkedInToken() {
  if (!HAS_REDIS) {
    return memoryToken || process.env.LINKEDIN_ACCESS_TOKEN;
  }
  try {
    const runtime = await redisCmd(["GET", LI_TOKEN_KEY]);
    return runtime || memoryToken || process.env.LINKEDIN_ACCESS_TOKEN;
  } catch (_) {
    return memoryToken || process.env.LINKEDIN_ACCESS_TOKEN;
  }
}

export async function setLinkedInToken(newToken) {
  const clean = String(newToken || "").trim();
  memoryToken = clean;
  if (!HAS_REDIS) return;
  try {
    await redisCmd(["SET", LI_TOKEN_KEY, clean]);
  } catch (_) {
    // Keep going even if Redis write fails
  }
}
