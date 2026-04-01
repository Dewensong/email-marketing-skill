from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import email_marketing_skill as ems


class FakeSMTP:
    def __init__(self) -> None:
        self.messages = []
        self.logged_in = None
        self.closed = False

    def login(self, username: str, password: str) -> None:
        self.logged_in = (username, password)

    def send_message(self, message) -> None:  # noqa: ANN001
        self.messages.append(message)

    def quit(self) -> None:
        self.closed = True


def make_args(**overrides: object) -> SimpleNamespace:
    defaults: dict[str, object] = {
        "state_dir": None,
        "config": None,
        "suppression_list": None,
        "preview_dir": None,
        "run_dir": None,
        "workspace_knowledge_dir": None,
        "audience_file": None,
        "campaign_brief": None,
        "preview_out": None,
        "preview_file": None,
        "run_id": None,
        "allow_resend": False,
        "force_outside_window": False,
        "sender_name": None,
        "sender_email": None,
        "smtp_host": None,
        "smtp_port": None,
        "smtp_username": None,
        "smtp_password": None,
        "security": None,
        "imap_host": None,
        "imap_port": None,
        "imap_username": None,
        "imap_password": None,
        "imap_sent_folder": None,
        "default_timezone": None,
        "default_unsubscribe_url": None,
        "report_file": None,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class EmailMarketingSkillTests(unittest.TestCase):
    def run_json_command(self, func, args: SimpleNamespace) -> dict[str, object]:  # noqa: ANN001
        output = io.StringIO()
        with redirect_stdout(output):
            result = func(args)
        self.assertEqual(result, 0)
        return json.loads(output.getvalue())

    def build_ready_config(self, tmp: str, *, with_imap: bool = True) -> Path:
        config_path = Path(tmp) / "sender-config.json"
        config = {
            "sender_name": "Growth Team",
            "sender_email": "team@example.com",
            "smtp_host": "smtp.example.com",
            "smtp_port": 465,
            "smtp_username": "team@example.com",
            "smtp_password": "secret",
            "security": "ssl",
            "imap_host": "imap.example.com" if with_imap else "",
            "imap_port": 993 if with_imap else "",
            "imap_username": "team@example.com" if with_imap else "",
            "imap_password": "secret" if with_imap else "",
            "imap_sent_folder": "Sent" if with_imap else "",
            "default_timezone": "UTC",
            "default_unsubscribe_url": "https://example.com/unsubscribe",
            "updated_at": "2026-04-01T00:00:00Z",
        }
        ems.save_json(config_path, config)
        return config_path

    def build_preview_file(
        self,
        tmp: str,
        *,
        consent_status: str = "subscribed",
        unsubscribe_url: str = "https://example.com/unsubscribe",
    ) -> Path:
        audience_path = Path(tmp) / "audience.csv"
        audience_path.write_text(
            "\n".join(
                [
                    "email,company,title,segment,consent,unsubscribe_url,timezone",
                    f"prospect@example.com,Orbit Labs,CTO,Product,{consent_status},{unsubscribe_url},UTC",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        brief_path = Path(tmp) / "campaign-brief.md"
        brief_path.write_text(
            "# Campaign Brief\n\nFocus on a low-hype pilot offer for engineering leaders.\n",
            encoding="utf-8",
        )
        preview_path = Path(tmp) / "preview.json"
        args = make_args(
            state_dir=tmp,
            audience_file=str(audience_path),
            campaign_brief=str(brief_path),
            preview_out=str(preview_path),
        )
        payload = self.run_json_command(ems.preview_campaign, args)
        self.assertEqual(payload["status"], "previewed")
        return preview_path

    def test_setup_creates_state_scaffold_and_example_campaign(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            payload = self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.assertEqual(payload["status"], "initialized")

            knowledge_dir = Path(tmp) / "knowledge"
            self.assertTrue((Path(tmp) / "sender-config.json").exists())
            self.assertTrue((Path(tmp) / "suppression-list.json").exists())
            self.assertTrue((knowledge_dir / "brand.md").exists())
            self.assertTrue((knowledge_dir / "product.md").exists())
            self.assertTrue((knowledge_dir / "audience.md").exists())
            self.assertTrue((knowledge_dir / "templates.md").exists())
            self.assertTrue((knowledge_dir / "send-policy.md").exists())
            self.assertTrue((knowledge_dir / "retrospective.md").exists())
            self.assertTrue((Path(tmp) / "examples" / "demo-campaign" / "audience.csv").exists())
            self.assertTrue((Path(tmp) / "examples" / "demo-campaign" / "campaign-brief.md").exists())

    def test_show_config_reports_not_configured_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            payload = self.run_json_command(ems.show_config, make_args(state_dir=tmp))
            self.assertEqual(payload["smtp_status"], "not_configured")
            self.assertEqual(payload["imap_status"], "not_configured")
            self.assertFalse(payload["send_ready"])

    def test_show_knowledge_prefers_workspace_override_over_local_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            workspace_dir = Path(tmp) / "workspace-knowledge"
            workspace_dir.mkdir()
            (workspace_dir / "brand.md").write_text("# Brand\n- Brand name: Workspace Brand\n", encoding="utf-8")

            payload = self.run_json_command(
                ems.show_knowledge,
                make_args(state_dir=tmp, workspace_knowledge_dir=str(workspace_dir)),
            )
            brand_info = payload["categories"]["brand"]
            effective_source = Path(brand_info["effective_source"])
            self.assertEqual(effective_source.parts[-2:], ("workspace-knowledge", "brand.md"))
            self.assertEqual(brand_info["effective_layer"], "workspace_override")

    def test_validate_audience_supports_multiple_formats_and_dedupes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "audience.txt": "a@example.com\na@example.com\nb@example.com\n",
                "audience.csv": "\n".join(
                    [
                        "email,company,role,consent,unsubscribe_url",
                        "a@example.com,Acme,CTO,subscribed,https://example.com/unsubscribe",
                        "a@example.com,Acme,CTO,subscribed,https://example.com/unsubscribe",
                        "b@example.com,Orbit,VP,unknown,https://example.com/unsubscribe",
                    ]
                )
                + "\n",
                "audience.md": "\n".join(
                    [
                        "| email | company_name | title | consent_status | unsubscribe_url |",
                        "| --- | --- | --- | --- | --- |",
                        "| a@example.com | Acme | CTO | subscribed | https://example.com/unsubscribe |",
                        "| b@example.com | Orbit | VP | unknown | https://example.com/unsubscribe |",
                    ]
                )
                + "\n",
                "audience.json": json.dumps(
                    [
                        {
                            "email": "a@example.com",
                            "company_name": "Acme",
                            "title": "CTO",
                            "consent_status": "subscribed",
                            "unsubscribe_url": "https://example.com/unsubscribe",
                        },
                        {
                            "email": "b@example.com",
                            "company_name": "Orbit",
                            "title": "VP",
                            "consent_status": "unknown",
                            "unsubscribe_url": "https://example.com/unsubscribe",
                        },
                    ],
                    indent=2,
                ),
            }

            for name, content in files.items():
                path = Path(tmp) / name
                path.write_text(content, encoding="utf-8")
                payload = self.run_json_command(ems.validate_audience_command, make_args(state_dir=tmp, audience_file=str(path)))
                with self.subTest(name=name):
                    self.assertEqual(payload["deduped_count"], 2)
                    self.assertLessEqual(payload["deduped_count"], 100)
                    self.assertTrue(payload["campaign_id"])

    def test_preview_campaign_writes_artifact_with_generated_subject_and_body(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            audience_path = Path(tmp) / "audience.csv"
            audience_path.write_text(
                "\n".join(
                    [
                        "email,company,title,segment,consent,unsubscribe_url,timezone",
                        "prospect@example.com,Orbit Labs,CTO,Product,subscribed,https://example.com/unsubscribe,UTC",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            brief_path = Path(tmp) / "campaign-brief.md"
            brief_path.write_text(
                "# Campaign Brief\n\nLead with a small pilot offer and mention delivery reliability.\n",
                encoding="utf-8",
            )
            preview_path = Path(tmp) / "preview.json"
            payload = self.run_json_command(
                ems.preview_campaign,
                make_args(
                    state_dir=tmp,
                    audience_file=str(audience_path),
                    campaign_brief=str(brief_path),
                    preview_out=str(preview_path),
                ),
            )
            artifact = json.loads(preview_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["preview_file"], str(preview_path))
            self.assertEqual(artifact["status"], "previewed")
            self.assertEqual(artifact["recipients"][0]["email"], "prospect@example.com")
            self.assertIn("Orbit Labs", artifact["recipients"][0]["subject"])
            self.assertIn("unsubscribe", artifact["recipients"][0]["body"].lower())
            self.assertEqual(artifact["knowledge_sources"]["brand"]["effective_layer"], "user_local")

    def test_send_campaign_blocks_unknown_consent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.build_ready_config(tmp)
            preview_path = self.build_preview_file(tmp, consent_status="unknown")
            with self.assertRaises(ValueError):
                ems.send_campaign(make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-unknown"))

    def test_send_campaign_blocks_missing_unsubscribe_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            config_path = self.build_ready_config(tmp)
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["default_unsubscribe_url"] = ""
            ems.save_json(config_path, config)
            preview_path = self.build_preview_file(tmp, unsubscribe_url="")
            with self.assertRaises(ValueError):
                ems.send_campaign(make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-no-unsub"))

    def test_send_campaign_blocks_outside_window_without_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.build_ready_config(tmp)
            preview_path = self.build_preview_file(tmp)
            with mock.patch.object(
                ems,
                "get_now_utc",
                return_value=datetime(2026, 1, 4, 22, 0, tzinfo=timezone.utc),
            ):
                with self.assertRaises(ValueError):
                    ems.send_campaign(make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-window"))

    def test_send_campaign_marks_verified_only_after_imap_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.build_ready_config(tmp, with_imap=True)
            preview_path = self.build_preview_file(tmp)
            fake_client = FakeSMTP()
            with mock.patch.object(ems, "create_smtp_client", return_value=fake_client):
                with mock.patch.object(
                    ems,
                    "verify_batch_in_sent_folder",
                    side_effect=lambda config, entries: {
                        "status": "verified",
                        "verified_at": "2026-04-01T00:10:00Z",
                        "verified_ids": [entry["message_id"] for entry in entries],
                        "missing_ids": [],
                        "folder": "Sent",
                    },
                ):
                    payload = self.run_json_command(
                        ems.send_campaign,
                        make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-verified"),
                    )
            self.assertEqual(payload["status"], "sent_folder_verified")
            self.assertEqual(payload["verified_count"], 1)

    def test_send_campaign_falls_back_to_manual_verification_without_imap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.build_ready_config(tmp, with_imap=False)
            preview_path = self.build_preview_file(tmp)
            fake_client = FakeSMTP()
            with mock.patch.object(ems, "create_smtp_client", return_value=fake_client):
                payload = self.run_json_command(
                    ems.send_campaign,
                    make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-manual"),
                )
            self.assertEqual(payload["status"], "needs_manual_verification")
            self.assertEqual(payload["needs_manual_verification_count"], 1)

    def test_duplicate_send_requires_allow_resend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.build_ready_config(tmp, with_imap=False)
            preview_path = self.build_preview_file(tmp)
            fake_client = FakeSMTP()
            with mock.patch.object(ems, "create_smtp_client", return_value=fake_client):
                self.run_json_command(
                    ems.send_campaign,
                    make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-once"),
                )
            with mock.patch.object(ems, "create_smtp_client", return_value=fake_client):
                with self.assertRaises(ValueError):
                    ems.send_campaign(make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-once"))

    def test_campaign_report_writes_retrospective_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_json_command(ems.setup_command, make_args(state_dir=tmp))
            self.build_ready_config(tmp, with_imap=False)
            preview_path = self.build_preview_file(tmp)
            fake_client = FakeSMTP()
            with mock.patch.object(ems, "create_smtp_client", return_value=fake_client):
                send_payload = self.run_json_command(
                    ems.send_campaign,
                    make_args(state_dir=tmp, preview_file=str(preview_path), run_id="run-report"),
                )
            report_payload = self.run_json_command(
                ems.campaign_report,
                make_args(state_dir=tmp, report_file=send_payload["run_report"]),
            )
            report_path = Path(report_payload["retrospective_file"])
            self.assertTrue(report_path.exists())
            self.assertIn("Retrospective", report_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
