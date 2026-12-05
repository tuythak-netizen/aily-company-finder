module.exports = async (req, res) => {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }

  const { pin, company, stage } = req.body || {};

  if (!process.env.APPROVE_PIN || String(pin).trim() !== String(process.env.APPROVE_PIN).trim()) {
    return res.status(401).json({ error: 'Galat Approval PIN!' });
  }

  if (!company || !stage) {
    return res.status(400).json({ error: 'Company aur stage zaroori hain.' });
  }

  const token = (process.env.GITHUB_TOKEN || '').trim();
  if (!token) {
    return res.status(500).json({ error: 'Vercel mein GITHUB_TOKEN missing hai!' });
  }

  const owner = 'tuythak-netizen';
  const repo = 'aily-company-finder';
  const path = 'public/companies.json';
  const apiUrl = `https://api.github.com/repos/${owner}/${repo}/contents/${path}`;

  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'User-Agent': 'Orvexa-Vercel-Agent',
  };

  try {
    const getRes = await fetch(apiUrl, { headers });
    if (!getRes.ok) {
      return res.status(500).json({ error: 'GitHub se companies.json load nahi hui.' });
    }

    const fileData = await getRes.json();
    const decoded = Buffer.from(fileData.content, 'base64').toString('utf8');
    const json = JSON.parse(decoded);

    let updated = false;
    if (Array.isArray(json.companies)) {
      for (const c of json.companies) {
        if (c.company === company) {
          c.pipeline_stage = stage;
          c.stage_updated_at = new Date().toISOString();
          updated = true;
          break;
        }
      }
    }

    if (!updated) {
      return res.status(404).json({ error: 'Company record nahi mila.' });
    }

    const updatedBase64 = Buffer.from(JSON.stringify(json, null, 2), 'utf8').toString('base64');

    const putRes = await fetch(apiUrl, {
      method: 'PUT',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: `Update stage for ${company} -> ${stage}`,
        content: updatedBase64,
        sha: fileData.sha,
      }),
    });

    if (!putRes.ok) {
      return res.status(500).json({ error: 'GitHub commit fail hua.' });
    }

    return res.status(200).json({ ok: true, company, stage });
  } catch (err) {
    return res.status(500).json({ error: err.message });
  }
};
