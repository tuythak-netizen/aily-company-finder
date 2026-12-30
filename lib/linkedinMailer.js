import nodemailer from "nodemailer";

function getGmailConfig() {
  const user = (
    process.env.GMAIL_USER ||
    process.env.SMTP_USER ||
    process.env.EMAIL_USER ||
    ""
  ).trim();

  const pass = (
    process.env.GMAIL_APP_PASSWORD ||
    process.env.GMAIL_PASS ||
    process.env.SMTP_PASS ||
    process.env.EMAIL_PASS ||
    ""
  ).trim();

  return { user, pass };
}

function getTransporter() {
  const { user, pass } = getGmailConfig();
  return nodemailer.createTransport({
    service: "gmail",
    auth: { user, pass },
  });
}

export async function sendPostApprovalEmail({ slot, draft, baseUrl, secret }) {
  const { user, pass } = getGmailConfig();
  if (!user || !pass) {
    return { sent: false, reason: "Gmail credentials not found in Vercel env" };
  }

  const transporter = getTransporter();
  const label = slot === "7pm" ? "7:00 PM IST" : "10:00 AM IST";
  const approveUrl = `${baseUrl}/api/linkedin/approve?slot=${slot}&action=approve&secret=${encodeURIComponent(secret)}`;
  const rejectUrl = `${baseUrl}/api/linkedin/generate?slot=${slot}&secret=${encodeURIComponent(secret)}`;
  const postHtml = String(draft.linkedin_post || "").replace(/\n/g, "<br/>");

  await transporter.sendMail({
    from: `"Orvexa LinkedIn Agent" <${user}>`,
    to: user,
    subject: `[Approval] LinkedIn Post — ${label}`,
    html: `
      <div style="font-family:sans-serif;max-width:600px;line-height:1.5;">
        <h2>Orvexa LinkedIn Draft (${label})</h2>
        <div style="padding:14px;border:1px solid #ddd;border-radius:8px;background:#f9f9f9;">
          ${postHtml}
        </div>
        <p style="margin-top:20px;">
          <a href="${approveUrl}" style="background:#0a66c2;color:#fff;padding:10px 18px;text-decoration:none;border-radius:6px;margin-right:10px;">
            Approve &amp; Publish
          </a>
          <a href="${rejectUrl}" style="background:#d93025;color:#fff;padding:10px 18px;text-decoration:none;border-radius:6px;">
            Reject &amp; Regenerate
          </a>
        </p>
      </div>
    `,
  });

  return { sent: true, to: user };
}

export async function sendSundayReviewEmail({ proposal, baseUrl, secret }) {
  const { user, pass } = getGmailConfig();
  if (!user || !pass) {
    return { sent: false, reason: "Gmail credentials not found in Vercel env" };
  }

  const transporter = getTransporter();
  const applyUrl = `${baseUrl}/api/linkedin/apply-learning?action=apply&secret=${encodeURIComponent(secret)}`;
  const skipUrl = `${baseUrl}/api/linkedin/apply-learning?action=skip&secret=${encodeURIComponent(secret)}`;

  await transporter.sendMail({
    from: `"Orvexa LinkedIn Agent" <${user}>`,
    to: user,
    subject: `[Sunday Review] Weekly LinkedIn Learning Rules`,
    html: `
      <div style="font-family:sans-serif;max-width:600px;line-height:1.5;">
        <h2>Weekly LinkedIn Learning Proposal</h2>
        <pre style="padding:14px;border:1px solid #ddd;border-radius:8px;background:#f9f9f9;white-space:pre-wrap;">${JSON.stringify(proposal, null, 2)}</pre>
        <p style="margin-top:20px;">
          <a href="${applyUrl}" style="background:#188038;color:#fff;padding:10px 18px;text-decoration:none;border-radius:6px;margin-right:10px;">
            Apply Rules
          </a>
          <a href="${skipUrl}" style="background:#5f6368;color:#fff;padding:10px 18px;text-decoration:none;border-radius:6px;">
            Skip This Week
          </a>
        </p>
      </div>
    `,
  });

  return { sent: true, to: user };
}
