#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import hashlib
import imaplib
import json
import os
import re
import shutil
import smtplib
from dataclasses import dataclass
from datetime import datetime, time, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parents[1]
STARTER_KNOWLEDGE_DIR = BASE_DIR / "knowledge" / "starter"
ENV_STATE_DIR = "EMAIL_MARKETING_SKILL_STATE_DIR"
KNOWLEDGE_CATEGORIES = (
    "brand",
    "product",
    "audience",
    "templates",
    "send-policy",
    "retrospective",
)
PREVIEW_SAMPLE_LIMIT = 5
BATCH_LIMIT = 100
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SMTP_REQUIRED_FIELDS = [
    "sender_name",
    "sender_email",
    "smtp_host",
    "smtp_port",
    "smtp_username",
    "smtp_password",
    "security",
]
IMAP_FIELDS = [
    "imap_host",
    "imap_port",
    "imap_username",
    "imap_password",
    "imap_sent_folder",
]
FIELD_ALIASES = {
    "email": ["email", "mail", "email_address"],
    "name": ["name", "contact_name", "contact", "full_name"],
    "company_name": ["company_name", "company", "account", "organization"],
    "title": ["title", "role", "job_title", "position"],
    "segment": ["segment", "persona", "audience_segment"],
    "timezone": ["timezone", "tz"],
    "consent_status": ["consent_status", "consent", "permission", "subscription_status"],
    "unsubscribe_url": ["unsubscribe_url", "unsubscribe", "opt_out_url", "optout_url"],
    "tags": ["tags", "tag", "labels"],
    "subject": ["subject"],
    "body": ["body", "content", "message"],
}
POSITIVE_CONSENT = {
    "subscribed",
    "opt_in",
    "opted_in",
    "confirmed",
    "yes",
    "true",
    "consented",
}
NEGATIVE_CONSENT = {
    "unsubscribed",
    "opt_out",
    "opted_out",
    "suppressed",
    "no",
    "false",
    "blocked",
}
COMMON_IMAP_DEFAULTS = {
    "gmail.com": {"imap_host": "imap.gmail.com", "imap_port": 993, "imap_sent_folder": '"[Gmail]/Sent Mail"'},
    "googlemail.com": {"imap_host": "imap.gmail.com", "imap_port": 993, "imap_sent_folder": '"[Gmail]/Sent Mail"'},
    "outlook.com": {"imap_host": "outlook.office365.com", "imap_port": 993, "imap_sent_folder": "Sent Items"},
    "hotmail.com": {"imap_host": "outlook.office365.com", "imap_port": 993, "imap_sent_folder": "Sent Items"},
    "qq.com": {"imap_host": "imap.qq.com", "imap_port": 993, "imap_sent_folder": "Sent Messages"},
    "163.com": {"imap_host": "imap.163.com", "imap_port": 993, "imap_sent_folder": "Sent"},
}
WEEKDAY_MAP = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}


@dataclass
class RuntimePaths:
    state_dir: Path
    config: Path
    suppression_list: Path
    campaign_log: Path
    preview_dir: Path
    run_dir: Path
    knowledge_dir: Path
    examples_dir: Path


class SafeFormatDict(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return ""


def get_now_utc() -> datetime:
    return datetime.now(timezone.utc)


def utc_now() -> str:
    return get_now_utc().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def default_state_dir() -> Path:
    env_raw = os.getenv(ENV_STATE_DIR)
    if env_raw:
        return Path(env_raw).expanduser()
    return Path.home() / ".email-marketing-skill"


def default_config_template() -> dict[str, Any]:
    return {
        "sender_name": "",
        "sender_email": "",
        "smtp_host": "",
        "smtp_port": 465,
        "smtp_username": "",
        "smtp_password": "",
        "security": "ssl",
        "imap_host": "",
        "imap_port": 993,
        "imap_username": "",
        "imap_password": "",
        "imap_sent_folder": "",
        "default_timezone": "UTC",
        "default_unsubscribe_url": "",
        "updated_at": "",
    }


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def resolve_runtime_paths(args: argparse.Namespace) -> RuntimePaths:
    state_dir = Path(args.state_dir).expanduser() if getattr(args, "state_dir", None) else default_state_dir()
    config = Path(args.config).expanduser() if getattr(args, "config", None) else state_dir / "sender-config.json"
    suppression_list = (
        Path(args.suppression_list).expanduser()
        if getattr(args, "suppression_list", None)
        else state_dir / "suppression-list.json"
    )
    preview_dir = Path(args.preview_dir).expanduser() if getattr(args, "preview_dir", None) else state_dir / "previews"
    run_dir = Path(args.run_dir).expanduser() if getattr(args, "run_dir", None) else state_dir / "campaign-runs"
    knowledge_dir = state_dir / "knowledge"
    examples_dir = state_dir / "examples"
    campaign_log = state_dir / "campaign-log.json"
    for path in [state_dir, preview_dir, run_dir, knowledge_dir, examples_dir]:
        path.mkdir(parents=True, exist_ok=True)
    return RuntimePaths(state_dir, config, suppression_list, campaign_log, preview_dir, run_dir, knowledge_dir, examples_dir)


def runtime_path_payload(paths: RuntimePaths) -> dict[str, str]:
    return {
        "state_dir": str(paths.state_dir),
        "config": str(paths.config),
        "suppression_list": str(paths.suppression_list),
        "campaign_log": str(paths.campaign_log),
        "preview_dir": str(paths.preview_dir),
        "run_dir": str(paths.run_dir),
        "knowledge_dir": str(paths.knowledge_dir),
        "examples_dir": str(paths.examples_dir),
    }


def suggest_imap_settings(sender_email: str) -> dict[str, Any]:
    domain = sender_email.strip().lower().split("@")[-1]
    settings = COMMON_IMAP_DEFAULTS.get(domain, {})
    if not settings:
        return {}
    return {**settings, "imap_username": sender_email.strip()}


def ensure_scaffold(paths: RuntimePaths, args: argparse.Namespace | None = None) -> None:
    existing_config = load_json(paths.config, default_config_template())
    merged = dict(default_config_template())
    merged.update(existing_config)
    if args:
        for key in [
            "sender_name",
            "sender_email",
            "smtp_host",
            "smtp_port",
            "smtp_username",
            "smtp_password",
            "security",
            "imap_host",
            "imap_port",
            "imap_username",
            "imap_password",
            "imap_sent_folder",
            "default_timezone",
            "default_unsubscribe_url",
        ]:
            value = getattr(args, key, None)
            if value not in {None, ""}:
                merged[key] = value
        if merged.get("sender_email"):
            defaults = suggest_imap_settings(str(merged["sender_email"]))
            for key, value in defaults.items():
                if not merged.get(key):
                    merged[key] = value
    if any(merged.values()):
        merged["updated_at"] = utc_now()
    save_json(paths.config, merged)
    if not paths.suppression_list.exists():
        save_json(paths.suppression_list, [])
    if not paths.campaign_log.exists():
        save_json(paths.campaign_log, [])
    for category in KNOWLEDGE_CATEGORIES:
        source = STARTER_KNOWLEDGE_DIR / f"{category}.md"
        target = paths.knowledge_dir / f"{category}.md"
        if not target.exists():
            shutil.copyfile(source, target)
    demo_dir = paths.examples_dir / "demo-campaign"
    demo_dir.mkdir(parents=True, exist_ok=True)
    audience_path = demo_dir / "audience.csv"
    brief_path = demo_dir / "campaign-brief.md"
    if not audience_path.exists():
        write_text(
            audience_path,
            "\n".join(
                [
                    "email,name,company_name,title,segment,consent_status,unsubscribe_url,timezone,tags",
                    "demo@example.com,Avery,Northstar Analytics,Head of Growth,SaaS,subscribed,https://example.com/unsubscribe,UTC,\"lifecycle,trial\"",
                ]
            )
            + "\n",
        )
    if not brief_path.exists():
        write_text(
            brief_path,
            "# Campaign Brief\n\nPromote a practical pilot for teams that want clearer segmentation and steadier delivery windows.\n",
        )


def normalize_key(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def validate_email(value: str) -> None:
    if not EMAIL_RE.match(value.strip().lower()):
        raise ValueError(f"Invalid email address: {value}")


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def missing_fields(config: dict[str, Any], fields: list[str]) -> list[str]:
    missing: list[str] = []
    for key in fields:
        value = config.get(key)
        if key.endswith("_port"):
            if value in {None, ""}:
                missing.append(key)
        elif is_blank(value):
            missing.append(key)
    return missing


def config_errors(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    sender_email = str(config.get("sender_email", "")).strip()
    if sender_email:
        try:
            validate_email(sender_email)
        except ValueError as exc:
            errors.append(str(exc))
    timezone_name = str(config.get("default_timezone", "")).strip()
    if timezone_name:
        try:
            ZoneInfo(timezone_name)
        except Exception:  # noqa: BLE001
            errors.append(f"Invalid default_timezone: {timezone_name}")
    security = str(config.get("security", "")).strip()
    if security and security not in {"ssl", "starttls", "plain"}:
        errors.append("security must be one of: ssl, starttls, plain")
    for port_field in ["smtp_port", "imap_port"]:
        port = config.get(port_field)
        if port in {None, ""}:
            continue
        try:
            if int(port) <= 0:
                errors.append(f"{port_field} must be a positive integer")
        except (TypeError, ValueError):
            errors.append(f"{port_field} must be a positive integer")
    return errors


def sanitize_config(config: dict[str, Any]) -> dict[str, Any]:
    masked = dict(config)
    for key in ["smtp_password", "imap_password"]:
        if masked.get(key):
            masked[key] = "***"
    return masked


def config_status_payload(config: dict[str, Any], paths: RuntimePaths) -> dict[str, Any]:
    smtp_missing = missing_fields(config, SMTP_REQUIRED_FIELDS)
    imap_missing = missing_fields(config, IMAP_FIELDS)
    errors = config_errors(config)
    smtp_ready = not smtp_missing and not errors
    imap_ready = not imap_missing and not errors
    overall = "configured" if smtp_ready else "not_configured"
    if errors:
        overall = "invalid"
    return {
        "status": overall,
        "smtp_status": "configured" if smtp_ready else "not_configured",
        "imap_status": "configured" if imap_ready else "not_configured",
        "send_ready": smtp_ready,
        "delivery_verification_ready": smtp_ready and imap_ready,
        "missing_fields": smtp_missing,
        "imap_missing_fields": imap_missing,
        "errors": errors,
        "config": sanitize_config(config),
        "paths": runtime_path_payload(paths),
    }


def ensure_smtp_ready(config: dict[str, Any], paths: RuntimePaths) -> None:
    status = config_status_payload(config, paths)
    if not status["send_ready"]:
        details = status["missing_fields"] or status["errors"] or [status["status"]]
        raise ValueError(f"Sender SMTP config is not ready: {', '.join(details)}")


def is_imap_ready(config: dict[str, Any]) -> bool:
    return not missing_fields(config, IMAP_FIELDS) and not config_errors(config)


def parse_markdown_table(text: str) -> list[dict[str, Any]]:
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    if len(lines) < 2:
        return []
    headers = [cell.strip() for cell in lines[0].strip("|").split("|")]
    rows: list[dict[str, Any]] = []
    for line in lines[2:]:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        rows.append({headers[index]: cells[index] if index < len(cells) else "" for index in range(len(headers))})
    return rows


def load_audience(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = load_json(path, [])
        if not isinstance(data, list):
            raise ValueError("Audience JSON must be an array.")
        rows: list[dict[str, Any]] = []
        for item in data:
            if isinstance(item, str):
                rows.append({"email": item})
            elif isinstance(item, dict):
                rows.append(item)
            else:
                raise ValueError("Unsupported audience JSON item type.")
        return rows
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    if suffix == ".md":
        return parse_markdown_table(path.read_text(encoding="utf-8-sig"))
    if suffix in {".txt", ".list"}:
        return [{"email": line.strip()} for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    raise ValueError(f"Unsupported audience file type: {suffix}")


def pick_value(record: dict[str, Any], field_name: str) -> Any:
    keyed = {normalize_key(str(key)): value for key, value in record.items()}
    for alias in FIELD_ALIASES[field_name]:
        value = keyed.get(normalize_key(alias))
        if value is not None:
            return value
    return ""


def normalize_tags(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raw = str(value).strip()
    if not raw:
        return []
    for separator in [";", "|"]:
        raw = raw.replace(separator, ",")
    return [item.strip() for item in raw.split(",") if item.strip()]


def canonicalize_consent(value: Any) -> str:
    raw = str(value).strip().lower()
    if not raw:
        return "unknown"
    normalized = raw.replace(" ", "_").replace("-", "_")
    if normalized in POSITIVE_CONSENT:
        return "subscribed"
    if normalized in NEGATIVE_CONSENT:
        return "unsubscribed"
    return "unknown"


def normalize_timezone(value: Any) -> str:
    raw = str(value).strip()
    if not raw:
        return ""
    try:
        ZoneInfo(raw)
    except Exception:  # noqa: BLE001
        raise ValueError(f"Invalid timezone: {raw}")
    return raw


def normalize_audience(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        email = str(pick_value(record, "email")).strip().lower()
        if not email:
            raise ValueError("Each audience record must contain email.")
        validate_email(email)
        if email in seen:
            continue
        seen.add(email)
        normalized.append(
            {
                "email": email,
                "name": str(pick_value(record, "name")).strip(),
                "company_name": str(pick_value(record, "company_name")).strip(),
                "title": str(pick_value(record, "title")).strip(),
                "segment": str(pick_value(record, "segment")).strip(),
                "timezone": normalize_timezone(pick_value(record, "timezone")),
                "consent_status": canonicalize_consent(pick_value(record, "consent_status")),
                "unsubscribe_url": str(pick_value(record, "unsubscribe_url")).strip(),
                "tags": normalize_tags(pick_value(record, "tags")),
                "subject": str(pick_value(record, "subject")).strip(),
                "body": str(pick_value(record, "body")).strip(),
            }
        )
    if len(normalized) > BATCH_LIMIT:
        raise ValueError(f"A single audience may contain at most {BATCH_LIMIT} recipients.")
    return normalized


def first_meaningful_paragraph(text: str) -> str:
    for chunk in text.split("\n\n"):
        stripped = chunk.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("- "):
            continue
        return " ".join(stripped.split())
    return ""


def parse_knowledge_values(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("- ") or ":" not in stripped:
            continue
        key, raw_value = stripped[2:].split(":", 1)
        values[normalize_key(key)] = raw_value.strip()
    return values


def read_knowledge_file(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {"content": "", "values": {}, "summary": ""}
    content = path.read_text(encoding="utf-8")
    return {
        "content": content,
        "values": parse_knowledge_values(content),
        "summary": first_meaningful_paragraph(content),
    }


def resolve_knowledge(paths: RuntimePaths, workspace_knowledge_dir: str | None) -> dict[str, Any]:
    bundle = {"categories": {}, "values": {}, "texts": {}}
    workspace_dir = Path(workspace_knowledge_dir).expanduser() if workspace_knowledge_dir else None
    for category in KNOWLEDGE_CATEGORIES:
        package_source = STARTER_KNOWLEDGE_DIR / f"{category}.md"
        local_source = paths.knowledge_dir / f"{category}.md"
        workspace_source = workspace_dir / f"{category}.md" if workspace_dir else None
        effective_source = package_source
        effective_layer = "package_starter"
        if local_source.exists():
            effective_source = local_source
            effective_layer = "user_local"
        if workspace_source and workspace_source.exists():
            effective_source = workspace_source
            effective_layer = "workspace_override"
        effective = read_knowledge_file(effective_source)
        bundle["categories"][category] = {
            "package_source": str(package_source),
            "local_source": str(local_source) if local_source.exists() else "",
            "workspace_source": str(workspace_source) if workspace_source and workspace_source.exists() else "",
            "effective_source": str(effective_source),
            "effective_layer": effective_layer,
            "summary": effective["summary"],
        }
        bundle["values"][category] = effective["values"]
        bundle["texts"][category] = effective["content"]
    bundle["resolution_order"] = [
        "package_starter",
        "user_local",
        "workspace_override",
        "campaign_brief",
        "row_fields",
    ]
    return bundle


def knowledge_value(bundle: dict[str, Any], category: str, key: str, fallback: str = "") -> str:
    return str(bundle["values"].get(category, {}).get(normalize_key(key), fallback)).strip() or fallback


def summarize_brief(text: str) -> str:
    if not text.strip():
        return ""
    paragraph = first_meaningful_paragraph(text)
    if paragraph:
        return paragraph[:240].strip()
    flattened = " ".join(
        line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")
    )
    return flattened[:240].strip()


def safe_format(template: str, mapping: dict[str, str]) -> str:
    return template.format_map(SafeFormatDict(mapping)).strip()


def derive_personalization_summary(record: dict[str, Any], brief_summary: str) -> str:
    parts: list[str] = []
    if record["company_name"]:
        parts.append(f"company={record['company_name']}")
    if record["title"]:
        parts.append(f"title={record['title']}")
    if record["segment"]:
        parts.append(f"segment={record['segment']}")
    if record["tags"]:
        parts.append(f"tags={', '.join(record['tags'])}")
    if brief_summary:
        parts.append(f"brief={brief_summary[:80]}")
    return "; ".join(parts) if parts else "generic outreach"


def derive_subject(record: dict[str, Any], bundle: dict[str, Any], brief_summary: str) -> str:
    if record["subject"]:
        return record["subject"]
    template = knowledge_value(bundle, "templates", "subject_formula", "{company_name}: a practical email growth idea")
    fallback = knowledge_value(bundle, "templates", "subject_fallback", "{offer_name} for {segment}")
    mapping = {
        "company_name": record["company_name"] or "your team",
        "name": record["name"],
        "title": record["title"],
        "segment": record["segment"] or "marketing teams",
        "offer_name": knowledge_value(bundle, "product", "offer_name", "your campaign"),
        "primary_benefit": knowledge_value(bundle, "product", "primary_benefit", "better reply quality"),
        "pain_hint": (brief_summary or knowledge_value(bundle, "audience", "default_pain_points", "manual outreach friction"))[:60],
    }
    rendered = safe_format(template, mapping)
    if rendered:
        return rendered
    return safe_format(fallback, mapping) or f"{mapping['company_name']}: a practical growth idea"


def derive_body(record: dict[str, Any], bundle: dict[str, Any], brief_summary: str, default_unsubscribe_url: str) -> str:
    if record["body"]:
        return record["body"]
    greeting = f"Hi {record['name']}," if record["name"] else "Hi there,"
    brand_name = knowledge_value(bundle, "brand", "brand_name", "Your Brand")
    sender_team = knowledge_value(bundle, "brand", "sender_team", "Growth Team")
    offer_name = knowledge_value(bundle, "product", "offer_name", "a practical pilot")
    offer_summary = knowledge_value(
        bundle,
        "product",
        "offer_summary",
        "a local-first workflow for audience validation, campaign previews, safer sends, and clean follow-up records",
    )
    primary_benefit = knowledge_value(bundle, "product", "primary_benefit", "more relevant campaigns")
    secondary_benefit = knowledge_value(bundle, "product", "secondary_benefit", "less manual follow-up")
    proof_point = knowledge_value(bundle, "product", "proof_point", "teams use it to turn ad-hoc outreach into a repeatable process")
    cta = knowledge_value(bundle, "product", "primary_cta", "If helpful, reply and I can share a small pilot outline.")
    unsubscribe_url = record["unsubscribe_url"] or default_unsubscribe_url
    context_line = f"I’m reaching out because {record['company_name'] or 'your team'} is likely balancing {primary_benefit} with {secondary_benefit}."
    if record["segment"]:
        context_line = f"I’m reaching out because teams in {record['segment']} often need {primary_benefit} without adding more operational drag."
    if brief_summary:
        context_line = f"{context_line} {brief_summary}"
    lines = [
        greeting,
        "",
        context_line,
        f"{brand_name} offers {offer_name}: {offer_summary}.",
        f"The goal is simple: {primary_benefit}, {secondary_benefit}, and a tighter send-review loop.",
        proof_point + ".",
        "",
        cta,
        "",
        f"Best,\n{sender_team}",
    ]
    if unsubscribe_url:
        lines.extend(["", f"Unsubscribe: {unsubscribe_url}"])
    return "\n".join(lines)


def load_suppression_list(path: Path) -> set[str]:
    raw = load_json(path, [])
    if isinstance(raw, dict):
        values = raw.get("emails", [])
    else:
        values = raw
    return {str(item).strip().lower() for item in values if str(item).strip()}


def preview_recipient(record: dict[str, Any], bundle: dict[str, Any], config: dict[str, Any], suppression: set[str], brief_summary: str) -> dict[str, Any]:
    recipient = dict(record)
    recipient["timezone"] = recipient["timezone"] or str(config.get("default_timezone", "UTC")).strip() or "UTC"
    recipient["unsubscribe_url"] = recipient["unsubscribe_url"] or str(config.get("default_unsubscribe_url", "")).strip()
    recipient["personalization_summary"] = derive_personalization_summary(recipient, brief_summary)
    recipient["subject"] = derive_subject(recipient, bundle, brief_summary)
    recipient["body"] = derive_body(recipient, bundle, brief_summary, str(config.get("default_unsubscribe_url", "")).strip())
    blocked_reasons: list[str] = []
    if recipient["consent_status"] != "subscribed":
        blocked_reasons.append(f"consent_status={recipient['consent_status']}")
    if not recipient["unsubscribe_url"]:
        blocked_reasons.append("missing_unsubscribe_url")
    if recipient["email"] in suppression:
        blocked_reasons.append("suppressed")
    recipient["blocked_reasons"] = blocked_reasons
    return recipient


def export_preview_recipient(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "email": record["email"],
        "name": record["name"],
        "company_name": record["company_name"],
        "title": record["title"],
        "segment": record["segment"],
        "timezone": record["timezone"],
        "consent_status": record["consent_status"],
        "unsubscribe_url": record["unsubscribe_url"],
        "tags": record["tags"],
        "personalization_summary": record["personalization_summary"],
        "subject": record["subject"],
        "body": record["body"],
        "blocked_reasons": record["blocked_reasons"],
    }


def build_hash(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def summarize_normalized_audience(raw_records: list[dict[str, Any]], normalized: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "raw_count": len(raw_records),
        "deduped_count": len(normalized),
        "subscribed_count": sum(1 for record in normalized if record["consent_status"] == "subscribed"),
        "unknown_consent_count": sum(1 for record in normalized if record["consent_status"] == "unknown"),
        "unsubscribed_count": sum(1 for record in normalized if record["consent_status"] == "unsubscribed"),
    }


def preview_file_path(paths: RuntimePaths, campaign_id: str, requested_path: str | None) -> Path:
    if requested_path:
        return Path(requested_path)
    return paths.preview_dir / f"preview-{campaign_id}.json"


def load_config(paths: RuntimePaths) -> dict[str, Any]:
    return load_json(paths.config, default_config_template())


def setup_command(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    ensure_scaffold(paths, args)
    payload = {
        "status": "initialized",
        "paths": runtime_path_payload(paths),
        "config_status": config_status_payload(load_config(paths), paths),
        "knowledge_files": [str(paths.knowledge_dir / f"{category}.md") for category in KNOWLEDGE_CATEGORIES],
        "example_files": [
            str(paths.examples_dir / "demo-campaign" / "audience.csv"),
            str(paths.examples_dir / "demo-campaign" / "campaign-brief.md"),
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def show_config(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    print(json.dumps(config_status_payload(load_config(paths), paths), ensure_ascii=False, indent=2))
    return 0


def show_knowledge(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    bundle = resolve_knowledge(paths, getattr(args, "workspace_knowledge_dir", None))
    print(json.dumps({"status": "ok", **bundle, "paths": runtime_path_payload(paths)}, ensure_ascii=False, indent=2))
    return 0


def validate_audience_command(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    raw_records = load_audience(Path(args.audience_file))
    normalized = normalize_audience(raw_records)
    campaign_id = build_hash(normalized)
    payload = {
        "status": "ok",
        "campaign_id": campaign_id,
        **summarize_normalized_audience(raw_records, normalized),
        "recommended_preview_file": str(preview_file_path(paths, campaign_id, None)),
        "sample_rows": normalized[: min(PREVIEW_SAMPLE_LIMIT, len(normalized))],
        "paths": runtime_path_payload(paths),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def preview_campaign(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    ensure_scaffold(paths)
    config = load_config(paths)
    suppression = load_suppression_list(paths.suppression_list)
    raw_records = load_audience(Path(args.audience_file))
    normalized = normalize_audience(raw_records)
    bundle = resolve_knowledge(paths, getattr(args, "workspace_knowledge_dir", None))
    brief_text = Path(args.campaign_brief).read_text(encoding="utf-8") if getattr(args, "campaign_brief", None) else ""
    brief_summary = summarize_brief(brief_text)
    prepared = [preview_recipient(record, bundle, config, suppression, brief_summary) for record in normalized]
    artifact_recipients = [export_preview_recipient(record) for record in prepared]
    campaign_id = build_hash({"brief": brief_summary, "recipients": artifact_recipients})
    artifact = {
        "status": "previewed",
        "campaign_id": campaign_id,
        "created_at": utc_now(),
        "audience_file": str(Path(args.audience_file)),
        "campaign_brief_file": str(Path(args.campaign_brief)) if getattr(args, "campaign_brief", None) else "",
        "knowledge_sources": bundle["categories"],
        "summary": {
            **summarize_normalized_audience(raw_records, normalized),
            "blocked_count": sum(1 for record in prepared if record["blocked_reasons"]),
        },
        "recipients": artifact_recipients,
        "review_note": "Review this preview artifact before send-campaign.",
    }
    preview_path = preview_file_path(paths, campaign_id, getattr(args, "preview_out", None))
    save_json(preview_path, artifact)
    payload = {
        "status": "previewed",
        "campaign_id": campaign_id,
        "preview_file": str(preview_path),
        **artifact["summary"],
        "sample_recipients": [
            {
                "email": record["email"],
                "subject": record["subject"],
                "blocked_reasons": record["blocked_reasons"],
                "personalization_summary": record["personalization_summary"],
            }
            for record in artifact_recipients[:PREVIEW_SAMPLE_LIMIT]
        ],
        "knowledge_sources": bundle["categories"],
        "paths": runtime_path_payload(paths),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def parse_weekdays(value: str) -> set[int]:
    raw = (value or "Mon-Fri").strip()
    if raw.lower() == "mon-fri":
        return {0, 1, 2, 3, 4}
    pieces: list[str] = []
    for chunk in raw.replace("/", ",").replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_raw, end_raw = [part.strip().lower() for part in chunk.split("-", 1)]
            start = WEEKDAY_MAP.get(start_raw)
            end = WEEKDAY_MAP.get(end_raw)
            if start is None or end is None:
                continue
            if start <= end:
                pieces.extend(str(item) for item in range(start, end + 1))
            else:
                pieces.extend(str(item) for item in list(range(start, 7)) + list(range(0, end + 1)))
            continue
        mapped = WEEKDAY_MAP.get(chunk.lower())
        if mapped is not None:
            pieces.append(str(mapped))
    weekdays = {int(item) for item in pieces}
    return weekdays or {0, 1, 2, 3, 4}


def parse_clock(value: str, fallback: str) -> time:
    raw = (value or fallback).strip()
    hour, minute = raw.split(":", 1)
    return time(int(hour), int(minute))


def send_policy(bundle: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    return {
        "weekdays": parse_weekdays(knowledge_value(bundle, "send-policy", "send_window_weekdays", "Mon-Fri")),
        "start": parse_clock(knowledge_value(bundle, "send-policy", "send_window_start", "09:00"), "09:00"),
        "end": parse_clock(knowledge_value(bundle, "send-policy", "send_window_end", "17:00"), "17:00"),
        "timezone_fallback": knowledge_value(bundle, "send-policy", "send_window_timezone_fallback", str(config.get("default_timezone", "UTC")).strip() or "UTC"),
    }


def within_send_window(recipient: dict[str, Any], bundle: dict[str, Any], config: dict[str, Any], now_utc: datetime) -> bool:
    policy = send_policy(bundle, config)
    timezone_name = recipient.get("timezone") or policy["timezone_fallback"]
    local_now = now_utc.astimezone(ZoneInfo(timezone_name))
    if local_now.weekday() not in policy["weekdays"]:
        return False
    start = policy["start"]
    end = policy["end"]
    current = local_now.timetz().replace(tzinfo=None)
    if start <= end:
        return start <= current <= end
    return current >= start or current <= end


def load_preview_artifact(path: Path) -> dict[str, Any]:
    artifact = load_json(path, {})
    if not isinstance(artifact, dict) or artifact.get("status") != "previewed":
        raise ValueError("send-campaign requires a preview artifact generated by preview-campaign.")
    return artifact


def guard_recipient_sendability(
    recipients: list[dict[str, Any]],
    suppression: set[str],
    bundle: dict[str, Any],
    config: dict[str, Any],
    force_outside_window: bool,
) -> None:
    now_utc = get_now_utc()
    for recipient in recipients:
        if recipient["email"] in suppression:
            raise ValueError(f"Recipient is suppressed: {recipient['email']}")
        if recipient["consent_status"] != "subscribed":
            raise ValueError(f"Recipient consent is not sendable: {recipient['email']} ({recipient['consent_status']})")
        if not recipient["unsubscribe_url"]:
            raise ValueError(f"Recipient is missing unsubscribe_url: {recipient['email']}")
        if not force_outside_window and not within_send_window(recipient, bundle, config, now_utc):
            raise ValueError(f"Recipient is outside the allowed send window: {recipient['email']}")


def build_message(config: dict[str, Any], recipient: dict[str, Any]) -> EmailMessage:
    message = EmailMessage()
    sender_email = config["sender_email"]
    message["From"] = f"{config['sender_name']} <{sender_email}>"
    message["To"] = recipient["email"]
    message["Subject"] = recipient["subject"]
    message["Message-ID"] = make_msgid(domain=sender_email.split("@")[-1])
    message.set_content(recipient["body"])
    return message


def create_smtp_client(config: dict[str, Any]) -> smtplib.SMTP:
    security = config["security"]
    host = config["smtp_host"]
    port = int(config["smtp_port"])
    if security == "ssl":
        client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        client = smtplib.SMTP(host, port, timeout=30)
        if security == "starttls":
            client.starttls()
    client.login(config["smtp_username"], config["smtp_password"])
    return client


def create_imap_client(config: dict[str, Any]) -> imaplib.IMAP4_SSL:
    client = imaplib.IMAP4_SSL(config["imap_host"], int(config["imap_port"]))
    client.login(config["imap_username"], config["imap_password"])
    return client


def search_message_id(client: imaplib.IMAP4_SSL, folder: str, message_id: str) -> bool:
    status, _ = client.select(folder, readonly=True)
    if status != "OK":
        raise ValueError(f"Cannot open IMAP folder: {folder}")
    status, data = client.search(None, "HEADER", "Message-ID", message_id)
    if status != "OK":
        raise ValueError("IMAP search failed.")
    matches = data[0].split() if data and data[0] else []
    return bool(matches)


def verify_batch_in_sent_folder(config: dict[str, Any], sent_entries: list[dict[str, Any]]) -> dict[str, Any]:
    verified_at = utc_now()
    if not sent_entries:
        return {"status": "skipped", "verified_at": verified_at, "verified_ids": [], "missing_ids": [], "folder": ""}
    if not is_imap_ready(config):
        return {
            "status": "not_configured",
            "verified_at": verified_at,
            "verified_ids": [],
            "missing_ids": [entry["message_id"] for entry in sent_entries],
            "folder": "",
        }
    client = create_imap_client(config)
    verified_ids: list[str] = []
    missing_ids: list[str] = []
    folder = config["imap_sent_folder"]
    try:
        for entry in sent_entries:
            if search_message_id(client, folder, entry["message_id"]):
                verified_ids.append(entry["message_id"])
            else:
                missing_ids.append(entry["message_id"])
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001
            pass
    return {
        "status": "verified" if not missing_ids else "missing_messages",
        "verified_at": verified_at,
        "verified_ids": verified_ids,
        "missing_ids": missing_ids,
        "folder": folder,
    }


def append_campaign_log(path: Path, entry: dict[str, Any]) -> None:
    current = load_json(path, [])
    if not isinstance(current, list):
        current = []
    current.append(entry)
    save_json(path, current)


def campaign_run_path(paths: RuntimePaths, campaign_id: str) -> Path:
    return paths.run_dir / f"{campaign_id}.json"


def guard_against_duplicate_campaign(run_path: Path, allow_resend: bool) -> None:
    if run_path.exists() and not allow_resend:
        existing = load_json(run_path, {})
        raise ValueError(
            f"Campaign already processed with campaign_id={existing.get('campaign_id', run_path.stem)}. "
            "Use --allow-resend only when you intentionally want to resend."
        )


def send_campaign(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    config = load_config(paths)
    artifact = load_preview_artifact(Path(args.preview_file))
    bundle = {
        "categories": artifact["knowledge_sources"],
        "values": {category: read_knowledge_file(Path(info["effective_source"]))["values"] for category, info in artifact["knowledge_sources"].items()},
        "texts": {},
    }
    suppression = load_suppression_list(paths.suppression_list)
    recipients = artifact["recipients"]
    guard_recipient_sendability(recipients, suppression, bundle, config, args.force_outside_window)
    ensure_smtp_ready(config, paths)
    run_path = campaign_run_path(paths, artifact["campaign_id"])
    guard_against_duplicate_campaign(run_path, args.allow_resend)
    run_id = args.run_id or f"campaign-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    report: dict[str, Any] = {
        "run_id": run_id,
        "campaign_id": artifact["campaign_id"],
        "preview_file": str(Path(args.preview_file)),
        "started_at": utc_now(),
        "completed_at": "",
        "smtp_status": "pending",
        "imap_status": "pending",
        "verified_at": "",
        "final_status": "pending",
        "summary": artifact["summary"],
        "knowledge_sources": artifact["knowledge_sources"],
        "recipients": [],
    }
    save_json(run_path, report)
    client = create_smtp_client(config)
    smtp_failures = 0
    try:
        for recipient in recipients:
            message = build_message(config, recipient)
            entry = {"recipient": recipient["email"], "subject": recipient["subject"], "message_id": message["Message-ID"], "status": "pending", "smtp_status": "pending", "imap_status": "pending", "verified_at": "", "failure_reason": ""}
            try:
                client.send_message(message)
                entry["status"] = "smtp_accepted"
                entry["smtp_status"] = "accepted"
            except Exception as exc:  # noqa: BLE001
                smtp_failures += 1
                entry["status"] = "failed"
                entry["smtp_status"] = "failed"
                entry["imap_status"] = "skipped"
                entry["failure_reason"] = str(exc)
            report["recipients"].append(entry)
            save_json(run_path, report)
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001
            pass
    report["smtp_status"] = "all_failed" if smtp_failures == len(recipients) else "partial_failure" if smtp_failures else "all_accepted"
    sent_entries = [entry for entry in report["recipients"] if entry["status"] == "smtp_accepted"]
    verification = verify_batch_in_sent_folder(config, sent_entries)
    report["imap_status"] = verification["status"]
    report["verified_at"] = verification.get("verified_at", "")
    verified_ids = set(verification.get("verified_ids", []))
    for entry in report["recipients"]:
        if entry["status"] != "smtp_accepted":
            continue
        if verification["status"] == "verified" and entry["message_id"] in verified_ids:
            entry["status"] = "sent_folder_verified"
            entry["imap_status"] = "verified"
            entry["verified_at"] = verification["verified_at"]
        else:
            entry["status"] = "needs_manual_verification"
            entry["imap_status"] = verification["status"]
            entry["verified_at"] = verification["verified_at"]
    verified_count = sum(1 for entry in report["recipients"] if entry["status"] == "sent_folder_verified")
    manual_count = sum(1 for entry in report["recipients"] if entry["status"] == "needs_manual_verification")
    failed_count = sum(1 for entry in report["recipients"] if entry["status"] == "failed")
    report["final_status"] = "sent_folder_verified" if verified_count and not manual_count and not failed_count else "failed" if failed_count == len(report["recipients"]) else "needs_manual_verification"
    report["completed_at"] = utc_now()
    save_json(run_path, report)
    append_campaign_log(paths.campaign_log, {"run_id": run_id, "campaign_id": artifact["campaign_id"], "preview_file": str(Path(args.preview_file)), "run_report": str(run_path), "completed_at": report["completed_at"], "final_status": report["final_status"], "verified_count": verified_count, "needs_manual_verification_count": manual_count, "failed_count": failed_count})
    print(json.dumps({"status": report["final_status"], "run_id": run_id, "campaign_id": artifact["campaign_id"], "run_report": str(run_path), "campaign_log": str(paths.campaign_log), "verified_count": verified_count, "needs_manual_verification_count": manual_count, "failed_count": failed_count}, ensure_ascii=False, indent=2))
    return 0


def build_retrospective_markdown(report: dict[str, Any], bundle: dict[str, Any]) -> str:
    metrics = knowledge_value(bundle, "retrospective", "metrics_to_capture", "replies, positives, negatives, manual follow-ups, deliverability issues")
    questions = knowledge_value(bundle, "retrospective", "questions", "What resonated, what blocked replies, and what should change next send?")
    return "\n".join(["# Retrospective", "", f"- Run ID: {report['run_id']}", f"- Campaign ID: {report['campaign_id']}", f"- Final status: {report['final_status']}", f"- Verified count: {sum(1 for item in report['recipients'] if item['status'] == 'sent_folder_verified')}", f"- Needs manual verification: {sum(1 for item in report['recipients'] if item['status'] == 'needs_manual_verification')}", f"- Failed count: {sum(1 for item in report['recipients'] if item['status'] == 'failed')}", "", "## Metrics To Capture", "", metrics, "", "## Questions", "", questions, "", "## Notes", "", "- Replies:", "- Positive signals:", "- Negative signals:", "- Next experiment:"])


def campaign_report(args: argparse.Namespace) -> int:
    paths = resolve_runtime_paths(args)
    report_path = Path(args.report_file)
    report = load_json(report_path, {})
    if not report:
        raise ValueError(f"Cannot load run report: {report_path}")
    bundle = resolve_knowledge(paths, getattr(args, "workspace_knowledge_dir", None))
    retrospective_path = report_path.with_name(f"retrospective-{report['run_id']}.md")
    write_text(retrospective_path, build_retrospective_markdown(report, bundle))
    print(json.dumps({"status": "reported", "run_id": report["run_id"], "campaign_id": report["campaign_id"], "final_status": report["final_status"], "retrospective_file": str(retrospective_path), "run_report": str(report_path)}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generic local-first email marketing skill CLI.")
    parser.add_argument("--state-dir", help="Override the local state directory.")
    parser.add_argument("--config", help="Override the sender config path.")
    parser.add_argument("--suppression-list", help="Override the suppression list path.")
    parser.add_argument("--preview-dir", help="Override the preview directory.")
    parser.add_argument("--run-dir", help="Override the campaign run-report directory.")
    parser.add_argument("--workspace-knowledge-dir", help="Optional workspace-level knowledge override directory.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    setup = subparsers.add_parser("setup", help="Initialize local config, knowledge files, and example campaign.")
    setup.add_argument("--sender-name")
    setup.add_argument("--sender-email")
    setup.add_argument("--smtp-host")
    setup.add_argument("--smtp-port", type=int)
    setup.add_argument("--smtp-username")
    setup.add_argument("--smtp-password")
    setup.add_argument("--security", choices=["ssl", "starttls", "plain"])
    setup.add_argument("--imap-host")
    setup.add_argument("--imap-port", type=int)
    setup.add_argument("--imap-username")
    setup.add_argument("--imap-password")
    setup.add_argument("--imap-sent-folder")
    setup.add_argument("--default-timezone")
    setup.add_argument("--default-unsubscribe-url")
    setup.set_defaults(func=setup_command)
    subparsers.add_parser("show-config", help="Show current sender configuration readiness.").set_defaults(func=show_config)
    subparsers.add_parser("show-knowledge", help="Show effective knowledge sources by category.").set_defaults(func=show_knowledge)
    validate = subparsers.add_parser("validate-audience", help="Validate and normalize an audience file.")
    validate.add_argument("--audience-file", required=True)
    validate.set_defaults(func=validate_audience_command)
    preview = subparsers.add_parser("preview-campaign", help="Generate a preview artifact from audience + brief.")
    preview.add_argument("--audience-file", required=True)
    preview.add_argument("--campaign-brief")
    preview.add_argument("--preview-out")
    preview.set_defaults(func=preview_campaign)
    send = subparsers.add_parser("send-campaign", help="Send an approved preview artifact.")
    send.add_argument("--preview-file", required=True)
    send.add_argument("--run-id")
    send.add_argument("--allow-resend", action="store_true")
    send.add_argument("--force-outside-window", action="store_true")
    send.set_defaults(func=send_campaign)
    report = subparsers.add_parser("campaign-report", help="Generate a lightweight retrospective from a run report.")
    report.add_argument("--report-file", required=True)
    report.set_defaults(func=campaign_report)
    return parser


def parse_args() -> argparse.Namespace:
    return build_parser().parse_args()


def main() -> int:
    args = parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
