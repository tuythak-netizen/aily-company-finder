const { safeCompareSecret, setSecurityHeaders, isSameOriginRequest, allowRequest } = require('./_security');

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
    return res.status(503).json({ error: 'Secure GitHub connection is not configured on the server.' });
  }

  if (body.mode && body.mode !== 'send_approved') {
    return res.status(400).json({ error: 'This endpoint only accepts the approved outreach workflow.' });
  }
  const mode = 'send_approved';
  const approvedNumbers = String(body.approved_numbers || 'ALL').trim();
  if (mode === 'send_approved' && approvedNumbers !== 'ALL' && !/^[1-9]\d*(,[1-9]\d*)*$/.test(approvedNumbers)) {
    return res.status(400).json({ error: 'Invalid approved company numbers.' });
  }

  const apiUrl = 'https://api.github.com/repos/tuythak-netizen/aily-company-finder/actions/workflows/daily.yml/dispatches';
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
        inputs: { mode, approved_numbers: approvedNumbers },
      }),
      signal: AbortSignal.timeout(20000),
    });

    if (response.status !== 204) {
      // Avoid returning GitHub response bodies, headers, or token-related details to the browser.
      return res.status(response.status === 401 || response.status === 403 ? 503 : 502).json({
        error: 'GitHub could not accept the workflow dispatch. Check the server-side token permissions.',
      });
    }
    return res.status(202).json({ ok: true, message: 'Workflow dispatch accepted.' });
  } catch (_) {
    return res.status(502).json({ error: 'Could not reach GitHub to start the workflow.' });
  }
};

module.exports.config = { api: { bodyParser: { sizeLimit: '8kb' } } };
