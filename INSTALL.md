# Install Guide

## Option A: install as a Claude Code skill

Claude Code looks for skills under `.claude/skills/`.

Install into the current project:

```bash
mkdir -p .claude/skills
git clone https://github.com/Dewensong/email-marketing-skill .claude/skills/email-marketing-skill
```

Or install globally:

```bash
git clone https://github.com/Dewensong/email-marketing-skill ~/.claude/skills/email-marketing-skill
```

## Option B: run it as a local CLI

Requirements:

- Python 3.11+
- Git

Install:

```bash
git clone https://github.com/Dewensong/email-marketing-skill.git
cd email-marketing-skill
python -m unittest discover -s tests -p "test_*.py"
```

## First-time setup

Create the local state scaffold:

```bash
python scripts/email_marketing_skill.py setup
```

Optionally fill the sender config in one pass:

```bash
python scripts/email_marketing_skill.py setup \
  --sender-name "Growth Team" \
  --sender-email "team@example.com" \
  --smtp-host "smtp.example.com" \
  --smtp-port 465 \
  --smtp-username "team@example.com" \
  --smtp-password "secret" \
  --security ssl \
  --default-timezone "UTC" \
  --default-unsubscribe-url "https://example.com/unsubscribe"
```

## Verify the install

```bash
python scripts/email_marketing_skill.py show-config
python scripts/email_marketing_skill.py show-knowledge
python -m unittest discover -s tests -p "test_*.py"
```

## Fastest demo

```bash
python scripts/email_marketing_skill.py preview-campaign \
  --audience-file examples/demo-campaign/audience.csv \
  --campaign-brief examples/demo-campaign/campaign-brief.md
```

Then review the preview artifact and send it:

```bash
python scripts/email_marketing_skill.py send-campaign \
  --preview-file "C:\\path\\to\\preview-xxxx.json"
```
