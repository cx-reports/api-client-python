import importlib
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

from cxreports_api_client import CxReportClientV1, CxReportsError


class StubHandler(BaseHTTPRequestHandler):
    def handle_request(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.server.last_url = urlsplit(self.path)
        self.server.last_body = self.rfile.read(length)
        status, headers, body = self.server.reply
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = handle_request

    def log_message(self, *args):
        pass


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), StubHandler)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = CxReportClientV1(f"http://127.0.0.1:{self.server.server_port}", 1, "token")

    def reply(self, status=200, body=b"", content_type="application/json", **headers):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.server.reply = (status, {"Content-Type": content_type, **headers}, body)

    @property
    def path(self):
        return self.server.last_url.path

    @property
    def query(self):
        return parse_qs(self.server.last_url.query)

    def test_returns_formats_other_than_pdf(self):
        self.reply(body=b"PK", content_type="application/zip")
        self.assertEqual(self.client.get_pdf(5), b"PK")
        self.assertEqual(self.client.post_pdf(5, {"format": "docx"}), b"PK")

    def test_html_export_is_not_a_login_page(self):
        self.reply(body=b"<html>", content_type="text/html", **{"Content-Disposition": "attachment"})
        self.assertEqual(self.client.get_export_content(7), b"<html>")

        self.reply(body=b"<html>", content_type="text/html")
        with self.assertRaises(CxReportsError) as caught:
            self.client.get_export_content(7)
        self.assertEqual(str(caught.exception), "Unauthenticated.")
        self.assertEqual(caught.exception.status_code, 401)

    def test_get_pdf_query(self):
        self.reply(body=b"%PDF", content_type="application/pdf")
        self.client.get_pdf(5, {"format": "docx", "accessible": True, "data": {"a": 1}, "password": "secret"})
        self.assertEqual(self.query, {"format": ["docx"], "accessible": ["True"], "data": ['{"a": 1}']})

    def test_params_use_standard_base64(self):
        self.reply(body=b"%PDF", content_type="application/pdf")
        self.client.get_pdf(5, {"params": {"t": "~~~???>>>"}})
        self.assertRegex(self.query["params"][0], r"[+/]")
        self.assertNotRegex(self.query["params"][0], r"[-_]")

    def test_preview_url_excludes_pages(self):
        self.reply(body={"nonce": "n"})
        url = self.client.get_preview_url(5, {"excludePages": [12, 15]})
        self.assertEqual(parse_qs(urlsplit(url).query), {"nonce": ["n"], "excludePages": ["12", "15"]})

    def test_get_job_run_entries(self):
        self.reply(body={"total": 0, "entries": []})
        self.assertEqual(self.client.get_job_run_entries(4, 9, status=["review", "failed"]), {"total": 0, "entries": []})
        self.assertEqual(self.path, "/api/v1/ws/1/jobs/4/runs/9/entries")
        self.assertEqual(self.query, {"status": ["review", "failed"], "offset": ["0"], "limit": ["100"]})

    def test_deliver_job_run_entries(self):
        self.reply(body={"queued": 2})
        self.assertEqual(self.client.deliver_job_run_entries(4, 9, entry_ids=[1, 2]), {"queued": 2})
        self.assertEqual(json.loads(self.server.last_body), {"entryIds": [1, 2]})

        self.client.deliver_job_run_entries(4, 9)
        self.assertEqual(self.server.last_body, b"")

        self.reply()
        self.assertIsNone(self.client.deliver_job_run_entries(4, 9))

    def test_errors_carry_status_and_server_message(self):
        for status, body, content_type, message in [
            (401, b'{"error":"No access."}', "application/json", "No access."),
            (403, b'{"error":"Limited token."}', "application/json", "Limited token."),
            (404, b"Job run not found.", "text/plain", "Job run not found."),
        ]:
            with self.subTest(status=status):
                self.reply(status, body, content_type)
                with self.assertRaises(CxReportsError) as caught:
                    self.client.get_jobs()
                self.assertEqual(caught.exception.status_code, status)
                self.assertIn(message, str(caught.exception))

    def test_401_without_message_is_unauthenticated(self):
        self.reply(401)
        with self.assertRaisesRegex(RuntimeError, r"^Unauthenticated\.$"):
            self.client.get_jobs()

    def test_deprecated_v1_import(self):
        with self.assertWarns(DeprecationWarning):
            v1 = importlib.import_module("v1")
        self.assertIs(v1.CxReportClientV1, CxReportClientV1)


if __name__ == "__main__":
    unittest.main()
