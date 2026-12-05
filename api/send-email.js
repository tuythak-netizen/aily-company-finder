const nodemailer = require('nodemailer');

module.exports = async (req, res) => {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }

  const { pin, emails } = req.body || {};

  if (!process.env.APPROVE_PIN || pin !== process.env.APPROVE_PIN) {
    return res.status(401).json({ error: 'Galat Approval PIN!' });
  }

  if (!Array.isArray(emails) || emails.length === 0) {
    return res.status(400).json({ error: 'Koi valid email nahi mila.' });
  }

  const transporter = nodemailer.createTransport({
    service: 'gmail',
    auth: {
      user: process.env.GMAIL_ADDRESS,
      pass: process.env.GMAIL_APP_PASSWORD,
    },
  });

  let sentCount = 0;
  const failed = [];

  for (const item of emails) {
    if (!item.to || !item.to.includes('@')) continue;
    try {
      await transporter.sendMail({
        from: `"Lalit | Orvexa Automation" <${process.env.GMAIL_ADDRESS}>`,
        to: item.to,
        subject: item.subject,
        text: item.body,
      });
      sentCount++;
    } catch (err) {
      failed.push(`${item.company}: ${err.message}`);
    }
  }

  return res.status(200).json({
    ok: true,
    sentCount,
    failed,
  });
};
