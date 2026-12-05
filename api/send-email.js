const nodemailer = require('nodemailer');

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
    } catch (err) {
      failed.push(`${item.company}: ${err.message}`);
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
