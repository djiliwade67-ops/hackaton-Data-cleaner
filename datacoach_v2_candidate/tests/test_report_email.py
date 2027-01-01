from __future__ import annotations

import os
import tempfile
import unittest
import io
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.reports.pdf_report import build_analytical_report_pdf
from backend.security.auth import TokenIdentityProvider
from backend.security.report_email import send_report_email


class ReportEmailTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        local_token = "test-local-session-token-000000000000000000000000"
        identity = TokenIdentityProvider({local_token: "local-owner"}, {"http://testserver"})
        self.client = TestClient(create_app(db_path=Path(self._tmp.name) / "test.db", identity=identity))
        self.headers = {"Authorization": f"Bearer {local_token}"}
        project = self.client.post("/api/projects", json={"name": "Projet Rapport"}, headers=self.headers).json()
        upload = self.client.post(
            f"/api/projects/{project['project_id']}/datasets", content=b"x\n1\n",
            headers={**self.headers, "X-File-Name": "data.csv", "Content-Type": "text/csv"},
        ).json()
        ref = upload["ref"]
        self.base = f"/api/projects/{ref['project_id']}/datasets/{ref['dataset_id']}/versions/{ref['version_id']}"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_email_route_requires_smtp_configuration(self) -> None:
        with patch.dict(os.environ, {
            "DATACOACH_SMTP_HOST": "", "DATACOACH_SMTP_USERNAME": "",
            "DATACOACH_SMTP_PASSWORD": "", "DATACOACH_SMTP_FROM": "",
        }, clear=False):
            response = self.client.post(f"{self.base}/report-email", headers=self.headers, json={
                "recipient": "jury@example.com", "dataset_name": "data.csv", "title": "Rapport",
                "html": "<!doctype html><html><body>Rapport complet</body></html>",
                "report": {},
            })
        self.assertEqual(response.status_code, 503)

    def test_email_route_sends_report_when_delivery_is_configured(self) -> None:
        payload = {
            "recipient": "jury@example.com", "dataset_name": "data.csv", "title": "Rapport",
            "html": "<!doctype html><html><body>Rapport complet</body></html>",
            "report": {
                "project_name": "Projet Rapport", "dataset_name": "data.csv", "scope": "2 lignes analysées",
                "kpis": [{"label": "Lignes", "value": "2"}],
                "findings": [{"kind": "Qualité", "title": "Complétude", "fact": "Aucune valeur manquante.",
                              "hypothesis": "Aucune causalité testée.", "takeaway": "Conserver le contrôle.",
                              "certainty": "2 observations; descriptif."}],
                "charts": [{"title": "Effectif par groupe", "chart_type": "bar", "x_label": "Groupe",
                            "y_label": "Nombre", "points": [{"x": "A", "y": 4}, {"x": "B", "y": 2}]}],
                "summary_text": "Profil local du dataset.",
                "profile_columns": [{"name": "region", "physical_type": "string", "missing": 0, "distinct_count": 2}],
            },
        }
        with patch("backend.api.app.report_email_configured", return_value=True), \
                patch("backend.api.app.deliver_report_email") as deliver:
            response = self.client.post(f"{self.base}/report-email", headers=self.headers, json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["sent"])
        deliver.assert_called_once()
        self.assertEqual(deliver.call_args.args[0], "jury@example.com")
        self.assertIn("Rapport complet", deliver.call_args.args[3])
        self.assertTrue(deliver.call_args.args[4].startswith(b"%PDF-"))

    def test_smtp_message_has_html_body_and_report_attachment(self) -> None:
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        env = {
            "DATACOACH_SMTP_HOST": "smtp.example.com", "DATACOACH_SMTP_PORT": "587",
            "DATACOACH_SMTP_USERNAME": "sender@example.com", "DATACOACH_SMTP_PASSWORD": "test-secret",
            "DATACOACH_SMTP_FROM": "sender@example.com", "DATACOACH_SMTP_STARTTLS": "true",
        }
        with patch.dict(os.environ, env, clear=False), patch("backend.security.report_email.smtplib.SMTP", return_value=smtp):
            send_report_email("jury@example.com", "Rapport", "data.csv",
                              "<!doctype html><html><body>Complet</body></html>", b"%PDF-1.4\nfixture")
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message.get_content_type(), "multipart/mixed")
        parts = list(message.iter_parts())
        self.assertTrue(any(part.get_content_type() == "multipart/alternative" for part in parts))
        attachment = next(part for part in parts if part.get_filename())
        self.assertEqual(attachment.get_filename(), "data-rapport.pdf")
        self.assertEqual(attachment.get_content_type(), "application/pdf")
        self.assertTrue(attachment.get_content().startswith(b"%PDF-"))

    def test_generated_pdf_contains_the_report_structure_and_charts(self) -> None:
        pdf = build_analytical_report_pdf({
            "title": "Analyse des élus", "dataset_name": "elus.csv", "scope": "1027 lignes analysées",
            "kpis": [{"label": "Élus", "value": "1027"}],
            "findings": [{"title": "Parité", "fact": "Fait mesuré : 50 %.",
                          "hypothesis": "Une explication possible, à vérifier.",
                          "takeaway": "Vérifier les effectifs.", "certainty": "Descriptif."}],
            "charts": [{"title": "Répartition par genre", "chart_type": "bar",
                        "points": [{"x": "Femmes", "y": 50}, {"x": "Hommes", "y": 50}]}],
            "profile_columns": [{"name": "region", "physical_type": "string", "missing": 1, "distinct_count": 3}],
        })
        self.assertTrue(pdf.startswith(b"%PDF-"))
        import pdfplumber
        with pdfplumber.open(io.BytesIO(pdf)) as document:
            text = "\n".join(page.extract_text() or "" for page in document.pages)
        for expected in ("Conclusions principales", "Analyses détaillées", "Fait mesuré",
                         "hypothèse", "Niveau de certitude", "Répartition par genre", "Profil des colonnes"):
            self.assertIn(expected.casefold(), text.casefold())


if __name__ == "__main__":
    unittest.main()
