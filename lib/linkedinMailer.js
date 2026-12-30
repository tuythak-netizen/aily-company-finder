import nodemailer from "nodemailer";

function escapeHtml(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function extractHashtags(text = "") {
  const matches = String(text).match(/#[a-zA-Z0-9_]+/g) || [];
  return [...new Set(matches)].slice(0, 8);
}

export async function sendPostApprovalEmail({ slot, draft, baseUrl, secret }) {
  const user = process.env.GMAIL_USER;
  const pass = process.env.GMAIL_APP_PASSWORD;
  if (!user || !pass) {
    return { sent: false, reason: "Gmail credentials missing in Vercel env" };
  }

  const transporter = nodemailer.createTransport({
    service: "gmail",
    auth: { user, pass },
  });

  const slotLabel = slot === "7pm" ? "7:00 PM IST" : "10:00 AM IST";
  const draftId = draft?.id || `${slot}-${Date.now()}`;
  const rawPost = String(draft?.linkedin_post || "");
  const isErrorDraft = !rawPost || rawPost.toLowerCase().includes("draft generation failed");
  const charCount = rawPost.length;
  const hashtags = extractHashtags(rawPost);
  const statusLabel = isErrorDraft ? "Generation Failed" : "Awaiting Approval";
  const statusBg = isErrorDraft ? "#fef2f2" : "#eff6ff";
  const statusColor = isErrorDraft ? "#dc2626" : "#1d4ed8";

  const formattedPost = escapeHtml(rawPost || "No draft content generated.").replace(/\n/g, "<br/>");
  const q = `slot=${encodeURIComponent(slot)}&draftId=${encodeURIComponent(draftId)}&secret=${encodeURIComponent(secret)}`;
  const approveUrl = `${baseUrl}/api/linkedin/approve?${q}&action=approve`;
  const editUrl = `${baseUrl}/api/linkedin/approve?${q}&action=edit`;
  const regenUrl = `${baseUrl}/api/linkedin/approve?${q}&action=regenerate`;
  const rejectUrl = `${baseUrl}/api/linkedin/approve?${q}&action=reject`;
  const dashboardUrl = `${baseUrl}/api/linkedin/dashboard?secret=${encodeURIComponent(secret)}`;

  const hashtagHtml = hashtags.length
    ? hashtags
        .map(
          (tag) =>
            `<span style="display:inline-block;background:#eff6ff;color:#1d4ed8;font-size:12px;font-weight:600;padding:4px 10px;border-radius:999px;margin:4px 6px 0 0;border:1px solid #bfdbfe;">${escapeHtml(tag)}</span>`
        )
        .join("")
    : `<span style="font-size:12px;color:#94a3b8;">No hashtags detected</span>`;

  const html = `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f1f5f9;padding:24px 10px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:580px;background-color:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e2e8f0;">
          <!-- Header -->
          <tr>
            <td style="background-color:#0f172a;padding:22px 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="color:#ffffff;font-size:20px;font-weight:800;letter-spacing:0.6px;">
                    ORVEXA
                  </td>
                  <td align="right">
                    <span style="display:inline-block;background-color:${statusBg};color:${statusColor};font-size:11px;font-weight:700;padding:5px 10px;border-radius:999px;">
                      ${statusLabel}
                    </span>
                  </td>
                </tr>
              </table>
              <div style="color:#f8fafc;font-size:16px;font-weight:600;margin-top:12px;">
                LinkedIn Post Awaiting Approval
              </div>
              <div style="color:#94a3b8;font-size:12px;margin-top:4px;">
                Scheduled: ${slotLabel} &nbsp;&middot;&nbsp; Draft ID: ${escapeHtml(draftId)}
              </div>
            </td>
          </tr>

          <!-- Metadata Row -->
          <tr>
            <td style="padding:16px 24px 0 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">
                <tr>
                  <td width="33%" style="padding:12px;border-right:1px solid #e2e8f0;">
                    <div style="font-size:11px;color:#64748b;text-transform:uppercase;font-weight:600;">Platform</div>
                    <div style="font-size:13px;color:#0f172a;font-weight:700;margin-top:2px;">LinkedIn</div>
                  </td>
                  <td width="33%" style="padding:12px;border-right:1px solid #e2e8f0;">
                    <div style="font-size:11px;color:#64748b;text-transform:uppercase;font-weight:600;">Schedule</div>
                    <div style="font-size:13px;color:#0f172a;font-weight:700;margin-top:2px;">${slotLabel}</div>
                  </td>
                  <td width="34%" style="padding:12px;">
                    <div style="font-size:11px;color:#64748b;text-transform:uppercase;font-weight:600;">Characters</div>
                    <div style="font-size:13px;color:#0f172a;font-weight:700;margin-top:2px;">${charCount} / 3000</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Post Preview -->
          <tr>
            <td style="padding:20px 24px;">
              <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.6px;color:#64748b;margin-bottom:8px;">
                Full Post Preview
              </div>
              <div style="background-color:#f8fafc;border:1px solid #e2e8f0;border-left:4px solid ${isErrorDraft ? "#dc2626" : "#2563eb"};border-radius:8px;padding:16px 18px;color:#1e293b;font-size:14px;line-height:1.65;">
                ${formattedPost}
              </div>
              <div style="margin-top:12px;">${hashtagHtml}</div>

              <!-- 4 Non-overlapping Action Buttons -->
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin-top:22px;">
                ${
                  isErrorDraft
                    ? ""
                    : `<tr>
                  <td colspan="2" style="padding-bottom:10px;">
                    <a href="${approveUrl}" style="display:block;text-align:center;background-color:#16a34a;color:#ffffff;text-decoration:none;font-size:14px;font-weight:700;padding:14px 12px;border-radius:10px;">
                      &#10003; Approve &amp; Publish
                    </a>
                  </td>
                </tr>`
                }
                <tr>
                  <td width="50%" style="padding-right:5px;padding-bottom:10px;">
                    <a href="${editUrl}" style="display:block;text-align:center;background-color:#2563eb;color:#ffffff;text-decoration:none;font-size:13px;font-weight:700;padding:12px 8px;border-radius:10px;">
                      &#9998; Edit Draft
                    </a>
                  </td>
                  <td width="50%" style="padding-left:5px;padding-bottom:10px;">
                    <a href="${regenUrl}" style="display:block;text-align:center;background-color:#f8fafc;color:#0f172a;text-decoration:none;font-size:13px;font-weight:700;padding:11px 8px;border-radius:10px;border:1.5px solid #cbd5e1;">
                      &#8635; Regenerate
                    </a>
                  </td>
                </tr>
                <tr>
                  <td colspan="2">
                    <a href="${rejectUrl}" style="display:block;text-align:center;background-color:#ffffff;color:#dc2626;text-decoration:none;font-size:13px;font-weight:700;padding:11px 12px;border-radius:10px;border:1.5px solid #dc2626;">
                      &#10005; Reject Draft
                    </a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="background-color:#f8fafc;padding:16px 24px;border-top:1px solid #e2e8f0;text-align:center;">
              <a href="${dashboardUrl}" style="color:#2563eb;text-decoration:none;font-size:12px;font-weight:600;">
                Open ORVEXA Approval Center &rarr;
              </a>
              <div style="color:#94a3b8;font-size:11px;margin-top:6px;">
                Automated notification from ORVEXA LinkedIn Publishing System
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>`;

  await transporter.sendMail({
    from: `"ORVEXA Approval Center" <${user}>`,
    to: process.env.APPROVAL_EMAIL || user,
    subject: `[ORVEXA] LinkedIn Post ${isErrorDraft ? "Generation Failed" : "Awaiting Approval"} — ${slotLabel}`,
    html,
  });

  return { sent: true };
}
