
const { safeCompareSecret, setSecurityHeaders, isSameOriginRequest, allowRequest } = require('./_security');

const OWNER = 'tuythak-netizen';
const REPOSITORY = 'aily-company-finder';
const WORKFLOW_FILE = 'daily.yml';
const MAX_APPROVED_EMAILS = 15;

function safeGitHubMessage(value) {
  if (typeof value !== 'string') return '';
  return value
    .replace(/[\r\n\t]+/g, ' ')
    .replace(/\s{2,}/g, ' ')
    .slice(0, 240);
}

module.exports = async (req, res) => {
  setSecurityHeaders(res);

  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return res.status(405).json({ error: 'Method not allowed' });
  }

  if (!allowRequest(req, 'workflow-dispatch', 8, 15 * 60 * 1000)) {
    return res.status(429).json({ error: 'Too many workflow requests. Try again later.' });
  }

  if (!isSameOriginRequest(req)) {
    return res.status(403).json({ error: 'Cross-origin request blocked.' });
  }

  const body = req.body && typeof req.body === 'object' ? req.body : {};
  const expectedPin = process.env.APPROVE_PIN || '';

  if (!safeCompareSecret(body.pin, expectedPin)) {
    return res.status(401).json({ error: 'Invalid approval PIN.' });
  }

  const token = (process.env.GITHUB_TOKEN || '').trim();
  if (!token) {
    return res.status(503).json({
      error: 'GITHUB_TOKEN is missing from the Vercel server environment. Add it under Project Settings → Environment Variables and redeploy.',
    });
  }

  if (body.mode && body.mode !== 'send_approved') {
    return res.status(400).json({ error: 'This endpoint only accepts the approved outreach workflow.' });
  }

  const approvedNumbers = String(body.approved_numbers || 'ALL').trim().toUpperCase();
  if (approvedNumbers !== 'ALL') {
    const parts = approvedNumbers.split(',').map(value => value.trim());
    const valid = parts.length > 0 &&
      parts.length <= MAX_APPROVED_EMAILS &&
      parts.every(value => /^[1-9]\d*$/.test(value)) &&
      new Set(parts).size === parts.length;

    if (!valid) {
      return res.status(400).json({
        error: `Choose ALL or up to ${MAX_APPROVED_EMAILS} unique positive company numbers.`,
      });
    }
  }

  const apiUrl = `https://api.github.com/repos/${OWNER}/${REPOSITORY}/actions/workflows/${WORKFLOW_FILE}/dispatches`;

  try {
    const response = await fetch(apiUrl, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'Orvexa-Secure-Workflow-Bridge',
      },
      body: JSON.stringify({
        ref: 'main',
        inputs: {
          mode: 'send_approved',
          approved_numbers: approvedNumbers,
        },
      }),
      signal: AbortSignal.timeout(20000),
    });

    if (response.status !== 204) {
      let githubPayload = {};
      try {
        githubPayload = await response.json();
      } catch (_) {
        githubPayload = {};
      }

      const githubMessage = safeGitHubMessage(githubPayload.message);
      const acceptedPermissions = safeGitHubMessage(
        response.headers && response.headers.get
          ? response.headers.get('x-accepted-github-permissions')
          : ''
      );

      if (response.status === 401 || response.status === 403) {
        return res.status(503).json({
          error: 'GitHub token access denied. Create a Fine-grained Personal Access Token for this repository and grant Actions: Read and write. The same token also needs Contents: Read and write to sync sent-email status. Then update Vercel GITHUB_TOKEN and redeploy.',
          github_status: response.status,
          github_message: githubMessage || 'Resource not accessible by this token.',
          accepted_permissions: acceptedPermissions || 'actions=write',
        });
      }

      return res.status(502).json({
        error: `GitHub rejected the workflow dispatch (HTTP ${response.status}). Check that Actions is enabled and daily.yml exists on main.`,
        github_message: githubMessage,
      });
    }

    return res.status(202).json({
      ok: true,
      message: 'Bulk approved-email workflow accepted. GitHub will send pending recipients one-by-one, up to 15.',
      approved_numbers: approvedNumbers,
    });
  } catch (error) {
    return res.status(502).json({
      error: 'Could not reach GitHub to start the workflow.',
      detail: safeGitHubMessage(error && error.message),
    });
  }
};

module.exports.config = { api: { bodyParser: { sizeLimit: '8kb' } } };
