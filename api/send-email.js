const nodemailer = require('nodemailer');

async function markSentInGitHub(sentCompanyNames) {
  const token = (process.env.GITHUB_TOKEN || '').trim();
  if (!token || sentCompanyNames.length === 0) return;

  const owner = 'tuythak-netizen';
  const repo = 'aily-company-finder';
  const path = 'public/companies.json';
  const apiUrl = `https://api.github.com/repos/${owner}/${repo}/contents/${path}`;

  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'User-Agent': 'Orvexa-Vercel-Agent',
  };

  const getRes = await fetch(apiUrl, { headers });
  if (!getRes.ok) return;

  const fileData = await getRes.json();
  const decoded = Buffer.from(fileData.content, 'base64').toString('utf8');
  const json = JSON.parse(decoded);

  const sentSet = new Set(sentCompanyNames);
  let changed = false;

  if (Array.isArray(json.companies)) {
    for (const c of json.companies) {
      if (sentSet.has(c.company) && c.email_status !== 'SENT') {
        c.email_status = 'SENT';
        c.sent_at = new Date().toISOString();
        changed = true;
      }
    }
  }

  if (!changed) return;

  const updatedBase64 = Buffer.from(JSON.stringify(json, null, 2), 'utf8').toString('base64');

  await fetch(apiUrl, {
    method: 'PUT',
    headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message: `Mark ${sentCompanyNames.length} email(s) as SENT`,
      content: updatedBase64,
      sha: fileData.sha,
    }),
  });
}

module.exports = async (req, res) => {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }

  const { pin, emails } = req.body || {};

  if (!process.env.APPROVE_PIN || String(pin).trim() !== String(process.env.APPROVE_PIN).trim()) {
    return res.status(401).json({ error: 'Galat Approval PIN!' });
  }

  const gmailUser = (process.env.GMAIL_ADDRESS || '').trim();
  const gmailPass = (process.env.GMAIL_APP_PASSWORD || '').replace(/\s+/g, '');

  if (!gmailUser || !gmailPass) {
    return res.status(500).json({ error: 'Vercel mein GMAIL_ADDRESS ya GMAIL_APP_PASSWORD missing hai!' });
  }

  if (!Array.isArray(emails) || emails.length === 0) {
    return res.status(400).json({ error: 'Koi valid email nahi mila.' });
  }

  const transporter = nodemailer.createTransport({
    host: 'smtp.gmail.com',
    port: 465,
    secure: true,
    auth: {
      user: gmailUser,
      pass: gmailPass,
    },
  });

  let sentCount = 0;
  const sentCompanies = [];
  const failed = [];

  for (const item of emails) {
    if (!item.to || !item.to.includes('@')) continue;
    try {
      await transporter.sendMail({
        from: `"Lalit | Orvexa Automation" <${gmailUser}>`,
        to: item.to.trim(),
        subject: item.subject,
        text: item.body,
      });
      sentCount++;
      sentCompanies.push(item.company);
    } catch (err) {
      failed.push(`${item.company}: ${err.message}`);
    }
  }

  if (sentCompanies.length > 0) {
    try {
      await markSentInGitHub(sentCompanies);
    } catch (syncErr) {
      // Email already sent; ignore GitHub sync error so response stays clean
    }
  }

  if (sentCount === 0 && failed.length > 0) {
    return res.status(500).json({ error: 'Gmail Error: ' + failed.join(' | ') });
  }

  return res.status(200).json({
    ok: true,
    sentCount,
    failed,
  });
};
