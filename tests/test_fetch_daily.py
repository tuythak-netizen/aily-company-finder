import json
import unittest
from unittest.mock import patch

import fetch_daily as app


class FakeImap:
    def __init__(self):
        self.selected = []
        self.fetched = []
        self.logged_out = False

    def login(self, user, password):
        return "OK", [b"logged in"]

    def select(self, folder, readonly=True):
        self.selected.append(folder)
        if folder == '"[Gmail]/Sent Mail"':
            return "OK", [b"2"]
        return "NO", [b"missing"]

    def search(self, charset, query):
        if query == "ALL":
            return "OK", [b"1 2"]
        raise AssertionError("Sent checker must not query Inbox/All Mail or UNSEEN")

    def fetch(self, sequence, query):
        self.fetched.append((sequence, query))
        headers = [
            b"To: Sales Team <sales@acme-components.com>, Owner <owner@gmail.com>\r\nCc: Buyer <procurement@other.in>\r\n\r\n",
            b"To: Enquiry <rfq@another-precision.in>\r\n\r\n",
        ]
        return "OK", [
            (b"1 (BODY[HEADER.FIELDS (TO CC BCC)] {100}", headers[0]),
            (b"2 (BODY[HEADER.FIELDS (TO CC BCC)] {50}", headers[1]),
            b")",
        ]

    def logout(self):
        self.logged_out = True
        return "BYE", [b"logged out"]


class FetchDailyTests(unittest.TestCase):
    def make_candidate(self, number):
        domain = f"company{number}.in"
        company = f"Precision Company {number} Pvt Ltd"
        return {
            "domain": domain,
            "url": f"https://{domain}/",
            "title": f"{company} CNC Machining Manufacturer",
            "page_title": f"{company} | CNC Machining",
            "headings": ["CNC Turning and VMC", "Custom customer drawings and RFQ enquiry"],
            "snippet": "Precision CNC components manufacturer accepting customer drawings and quotation enquiries.",
            "emails": [f"sales@{domain}"],
            "phones": ["+919876543210"],
            "linkedin": "",
            "pages_scanned": 4,
            "evidence_urls": [f"https://{domain}/", f"https://{domain}/capabilities"],
            "site_summary": (
                "CNC turning VMC custom components customer drawings RFQ enquiry quotation "
                "manufacturer manufacturing precision machined components."
            ),
        }

    def test_candidate_pool_target_is_200(self):
        self.assertEqual(app.TARGET_CANDIDATE_POOL, 200)
        self.assertEqual(app.TARGET_QUALIFIED, 15)

    def test_url_validation_rejects_local_and_non_http_urls(self):
        self.assertFalse(app.is_valid_site("http://127.0.0.1/admin"))
        self.assertFalse(app.is_valid_site("http://localhost/private"))
        self.assertFalse(app.is_valid_site("file:///etc/passwd"))
        self.assertFalse(app.is_valid_site("https://example.com/file.pdf"))
        self.assertTrue(app.is_valid_site("https://example.com/about"))

    def test_sent_folder_check_only_scans_sent_recipients(self):
        fake = FakeImap()
        with patch.object(app.imaplib, "IMAP4_SSL", return_value=fake), \
             patch.object(app, "GMAIL_ADDRESS", "sender@example.com"), \
             patch.object(app, "GMAIL_APP_PASSWORD", "app-password"):
            domains, names, ok = app.check_gmail_banned()
        self.assertTrue(ok)
        self.assertIn("acme-components.com", domains)
        self.assertIn("other.in", domains)
        self.assertIn("another-precision.in", domains)
        self.assertIn("owner@gmail.com", app.GMAIL_SENT_EMAILS)
        self.assertNotIn("gmail.com", domains)
        self.assertEqual(fake.selected, ['"[Gmail]/Sent Mail"'])
        self.assertEqual(len(fake.fetched), 1)
        self.assertEqual(fake.fetched[0][0], b"1,2")
        self.assertTrue(fake.logged_out)

    def test_discovery_stops_before_search_when_gmail_check_fails(self):
        with patch.object(app, "check_gmail_banned", return_value=(set(), set(), False)), \
             patch.object(app, "search_web_batch") as search_mock, \
             patch.object(app, "check_hubspot_banned") as hubspot_mock:
            with self.assertRaises(SystemExit):
                app.main()
        search_mock.assert_not_called()
        hubspot_mock.assert_not_called()


    def test_exact_free_mail_recipient_sent_before_is_rejected(self):
        search_hit = {
            "href": "https://newprospect.in/",
            "title": "New Prospect Precision Engineering",
            "body": "CNC manufacturer accepting custom customer drawings and RFQ quotations.",
            "query": "test query",
        }
        site_info = {
            "reachable": True,
            "page_title": "New Prospect Precision Engineering",
            "headings": ["CNC turning", "Customer drawings and RFQ"],
            "emails": ["owner@gmail.com"],
            "phones": [],
            "linkedin": "",
            "pages_scanned": 3,
            "evidence_urls": ["https://newprospect.in/"],
            "site_summary": "CNC turning custom customer drawings RFQ quotation manufacturer manufacturing.",
        }
        with patch.object(app, "search_web_batch", return_value=[search_hit]), \
             patch.object(app, "scrape_website_details", return_value=site_info), \
             patch.object(app, "GMAIL_SENT_EMAILS", {"owner@gmail.com"}):
            candidates, duplicates = app.collect_candidates(set(), set(), ["test query"], set())
        self.assertEqual(candidates, [])
        self.assertEqual(duplicates, 1)

    def test_strict_qualification_does_not_fill_with_weak_candidates(self):
        good = self.make_candidate(1)
        weak = self.make_candidate(2)
        weak["title"] = "General Engineering Services"
        weak["page_title"] = "General Engineering Services"
        weak["headings"] = ["General services", "Industrial products"]
        weak["snippet"] = "Industrial products and distribution services."
        weak["site_summary"] = "General engineering services and product distribution."
        qualified, rejected = app.deterministic_strict_qualify([good, weak], 15)
        self.assertEqual(len(qualified), 1)
        self.assertEqual(qualified[0]["domain"], good["domain"])
        self.assertEqual(qualified[0]["employee_size"], "Not verified from public website")
        self.assertEqual(qualified[0]["decision_maker"], "Not verified")
        self.assertGreaterEqual(qualified[0]["lead_score"], app.MIN_QUALIFY_SCORE)
        self.assertGreaterEqual(rejected, 1)


    def test_hubspot_paginates_past_first_100_records(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload
            def raise_for_status(self):
                return None
            def json(self):
                return self.payload

        responses = [
            FakeResponse({
                "results": [{"properties": {"domain": "first.example.in", "name": "First Engineering"}}],
                "paging": {"next": {"after": "cursor-2"}},
            }),
            FakeResponse({
                "results": [{"properties": {"domain": "second.example.in", "name": "Second Components"}}],
            }),
        ]
        with patch.object(app, "HUBSPOT_ACCESS_TOKEN", "read-token"), \
             patch.object(app.requests, "get", side_effect=responses) as get_mock:
            domains, names, ok = app.check_hubspot_banned()
        self.assertTrue(ok)
        self.assertEqual(domains, {"first.example.in", "second.example.in"})
        self.assertEqual(get_mock.call_count, 2)
        self.assertEqual(get_mock.call_args_list[1].kwargs["params"]["after"], "cursor-2")

    def test_all_workflow_modes_check_gmail_before_action(self):
        with patch.object(app, "RUN_MODE", "send_approved"), \
             patch.object(app, "check_gmail_banned", return_value=(set(), set(), False)), \
             patch.object(app, "run_send_approved") as send_mock:
            with self.assertRaises(SystemExit):
                app.main()
        send_mock.assert_not_called()

    def test_dashboard_does_not_embed_pin_or_send_github_pat_from_browser(self):
        html = (app.os.path.join(app.os.path.dirname(__file__), "..", "public", "index.html"))
        with open(html, encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn('const OUTREACH_PIN = "0420"', source)
        self.assertNotIn('Authorization: `Bearer ${pat}`', source)
        self.assertIn('fetch("/api/run-workflow"', source)
        self.assertIn("escapeHtml(value)", source)

    def test_ai_reviews_entire_pool_and_cannot_inject_new_domain(self):
        candidates = [self.make_candidate(i) for i in range(41)]
        prompts = []

        def fake_gemini(prompt):
            prompts.append(prompt)
            after = prompt.split("Candidates to evaluate (", 1)[1].split("):" , 1)[1].lstrip()
            batch = json.loads(after)
            evaluations = [
                {"domain": item["domain"], "qualified": True, "score": 90, "reason": "Supported by supplied website evidence."}
                for item in batch
            ]
            evaluations.append({"domain": "invented-company.example", "qualified": True, "score": 100, "reason": "Injected domain"})
            return {"evaluations": evaluations}

        with patch.object(app, "call_gemini", side_effect=fake_gemini), \
             patch.object(app, "call_groq", return_value=None):
            selected, rejected, metadata = app.select_top15_from_250_pool(candidates, {"notes": []}, 15)

        self.assertEqual(len(prompts), 2)
        self.assertEqual(metadata["ai_batches_attempted"], 2)
        self.assertEqual(metadata["ai_batches_completed"], 2)
        self.assertEqual(len(selected), 15)
        self.assertTrue(all(item["domain"] in {c["domain"] for c in candidates} for item in selected))
        self.assertTrue(all(item["ai_reviewed"] for item in selected))
        self.assertFalse(any(item["domain"] == "invented-company.example" for item in selected))


if __name__ == "__main__":
    unittest.main()
