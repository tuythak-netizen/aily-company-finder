const nodemailer = require('nodemailer');
const { safeCompareSecret, setSecurityHeaders, isSameOriginRequest, allowRequest } = require('./_security');

const EMAIL_RE = /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/;

async function markSentInGitHub(sentCompanyNames) {
  const token = (process.env.GITHUB_TOKEN || '').trim();
  if (!token || sentCompanyNames.length === 0) return false;

  const apiUrl = 'https://api.github.com/repos/tuythak-netizen/aily-company-finder/contents/public/companies.json';
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: 'application/vnd.github+json',
    'User-Agent': 'Orvexa-Secure-Outreach-Bridge',
    'X-GitHub-Api-Version': '2022-11-28',
  };
  const getRes = await fetch(apiUrl, { headers, signal: AbortSignal.timeout(15000) });
  if (!getRes.ok) return false;
  const fileData = await getRes.json();
  const json = JSON.parse(Buffer.from(fileData.content || '', 'base64').toString('utf8'));
  if (!Array.isArray(json.companies)) return false;

  const sentSet = new Set(sentCompanyNames);
  let changed = false;
  for (const company of json.companies) {
    if (sentSet.has(company.company) && company.email_status !== 'SENT') {
      company.email_status = 'SENT';
      company.sent_at = new Date().toISOString();
      changed = true;
    }
  }
  if (!changed) return true;

  const putRes = await fetch(apiUrl, {
    method: 'PUT',
    headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message: `Mark ${sentCompanyNames.length} approved outreach email(s) as sent`,
      content: Buffer.from(JSON.stringify(json, null, 2), 'utf8').toString('base64'),
      sha: fileData.sha,
    }),
    signal: AbortSignal.timeout(20000),
  });
  return putRes.ok;
}

module.exports = async (req, res) => {
  setSecurityHeaders(res);
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return res.status(405).json({ error: 'Method not allowed' });
  }
  if (!allowRequest(req, 'send-email', 5, 60 * 60 * 1000)) {
    return res.status(429).json({ error: 'Too many email requests. Try again later.' });
  }
  if (!isSameOriginRequest(req)) {
    return res.status(403).json({ error: 'Cross-origin request blocked.' });
  }

  const body = req.body && typeof req.body === 'object' ? req.body : {};
  if (!safeCompareSecret(body.pin, process.env.APPROVE_PIN || '')) {
    return res.status(401).json({ error: 'Invalid approval PIN.' });
  }

  const gmailUser = (process.env.GMAIL_ADDRESS || '').trim();
  const gmailPass = (process.env.GMAIL_APP_PASSWORD || '').replace(/\s+/g, '');
  if (!gmailUser || !gmailPass) {
    return res.status(503).json({ error: 'Gmail SMTP is not configured on the server.' });
  }

  if (!Array.isArray(body.emails) || body.emails.length === 0 || body.emails.length > 15) {
    return res.status(400).json({ error: 'Provide between 1 and 15 approved emails.' });
  }

  const validated = [];
  const uniqueRecipients = new Set();
  for (const item of body.emails) {
    if (!item || typeof item !== 'object') continue;
    const to = typeof item.to === 'string' ? item.to.trim().toLowerCase() : '';
    const subject = typeof item.subject === 'string' ? item.subject.trim() : '';
    const text = typeof item.body === 'string' ? item.body : '';
    const company = typeof item.company === 'string' ? item.company.trim() : '';
    if (!EMAIL_RE.test(to) || subject.length < 1 || subject.length > 180 || /[\r\n]/.test(subject) ||
        text.length < 1 || text.length > 12000 || !company || company.length > 160 || /[\r\n]/.test(company)) {
      continue;
    }
    if (uniqueRecipients.has(to)) continue;
    uniqueRecipients.add(to);
    validated.push({ to, subject, text, company });
  }
  if (!validated.length) return res.status(400).json({ error: 'No valid approved email entries were supplied.' });

  const transporter = nodemailer.createTransport({
    host: 'smtp.gmail.com',
    port: 465,
    secure: true,
    auth: { user: gmailUser, pass: gmailPass },
    connectionTimeout: 15000,
    greetingTimeout: 10000,
    socketTimeout: 20000,
  });

  let sentCount = 0;
  const sentCompanies = [];
  const failed = [];
  for (const item of validated) {
    try {
      await transporter.sendMail({
        from: `"Lalit | Orvexa Automation" <${gmailUser}>`,
        to: item.to,
        subject: item.subject,
        text: item.text,
      });
      sentCount += 1;
      sentCompanies.push(item.company);
    } catch (_) {
      failed.push({ company: item.company, reason: 'SMTP delivery failed.' });
    }
  }
  try { transporter.close(); } catch (_) {}

  let githubSynced = false;
  if (sentCompanies.length) {
    try { githubSynced = await markSentInGitHub(sentCompanies); } catch (_) { githubSynced = false; }
  }

  if (sentCount === 0) return res.status(502).json({ ok: false, sentCount: 0, failed });
  return res.status(200).json({ ok: true, sentCount, failed, githubSynced });
};

module.exports.config = { api: { bodyParser: { sizeLimit: '256kb' } } };
