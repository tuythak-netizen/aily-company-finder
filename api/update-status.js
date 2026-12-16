const { safeCompareSecret, setSecurityHeaders, isSameOriginRequest, allowRequest } = require('./_security');

module.exports = async (req, res) => {
  setSecurityHeaders(res);
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return res.status(405).json({ error: 'Method not allowed' });
  }
  if (!allowRequest(req, 'update-status', 30, 15 * 60 * 1000)) {
    return res.status(429).json({ error: 'Too many status updates. Try again later.' });
  }
  if (!isSameOriginRequest(req)) {
    return res.status(403).json({ error: 'Cross-origin request blocked.' });
  }

  const body = req.body && typeof req.body === 'object' ? req.body : {};
  if (!safeCompareSecret(body.pin, process.env.APPROVE_PIN || '')) {
    return res.status(401).json({ error: 'Invalid approval PIN.' });
  }

  const company = typeof body.company === 'string' ? body.company.trim() : '';
  const stage = typeof body.stage === 'string' ? body.stage.trim() : '';
  if (!company || company.length > 160 || /[\r\n<>]/.test(company) ||
      !stage || stage.length > 60 || !/^[\p{L}\p{N} _-]+$/u.test(stage)) {
    return res.status(400).json({ error: 'Valid company and pipeline stage are required.' });
  }

  const token = (process.env.GITHUB_TOKEN || '').trim();
  if (!token) {
    return res.status(503).json({ error: 'Secure GitHub connection is not configured on the server.' });
  }

  const apiUrl = 'https://api.github.com/repos/tuythak-netizen/aily-company-finder/contents/public/companies.json';
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'User-Agent': 'Orvexa-Secure-Status-Bridge',
    'X-GitHub-Api-Version': '2022-11-28',
  };

  try {
    const getRes = await fetch(apiUrl, { headers, signal: AbortSignal.timeout(15000) });
    if (!getRes.ok) return res.status(502).json({ error: 'Could not load the lead register from GitHub.' });
    const fileData = await getRes.json();
    const json = JSON.parse(Buffer.from(fileData.content || '', 'base64').toString('utf8'));
    if (!json || !Array.isArray(json.companies)) {
      return res.status(502).json({ error: 'The GitHub lead register has an invalid structure.' });
    }

    const record = json.companies.find((item) => item.company === company);
    if (!record) return res.status(404).json({ error: 'Company record not found.' });
    record.pipeline_stage = stage;
    record.stage_updated_at = new Date().toISOString();

    const putRes = await fetch(apiUrl, {
      method: 'PUT',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: `Update pipeline stage for ${company.slice(0, 80)}`,
        content: Buffer.from(JSON.stringify(json, null, 2), 'utf8').toString('base64'),
        sha: fileData.sha,
      }),
      signal: AbortSignal.timeout(20000),
    });
    if (putRes.status === 409 || putRes.status === 422) {
      return res.status(409).json({ error: 'The lead register changed simultaneously. Refresh and retry.' });
    }
    if (!putRes.ok) return res.status(502).json({ error: 'GitHub could not save the pipeline update.' });
    return res.status(200).json({ ok: true, company, stage });
  } catch (_) {
    return res.status(502).json({ error: 'Unable to update the pipeline stage.' });
  }
};

module.exports.config = { api: { bodyParser: { sizeLimit: '8kb' } } };
