# email-marketing-skill

A reusable, local-first email marketing skill with preview-first drafting, SMTP sending, optional IMAP verification, and an editable knowledge base.

## What It Is

This repo turns a project-specific marketer helper into a generic workflow:

- validate audience files
- resolve brand/product/context knowledge
- generate a reviewable preview artifact
- send only the approved artifact
- optionally verify sent-folder state through IMAP
- leave a run report and retrospective template behind

## Commands

- `setup`
- `show-config`
- `show-knowledge`
- `validate-audience`
- `preview-campaign`
- `send-campaign`
- `campaign-report`

## Install

### As a Claude Code skill

```bash
mkdir -p .claude/skills
git clone https://github.com/Dewensong/email-marketing-skill .claude/skills/email-marketing-skill
```

### As a local CLI

```bash
git clone https://github.com/Dewensong/email-marketing-skill.git
cd email-marketing-skill
python -m unittest discover -s tests -p "test_*.py"
```

## Fastest Flow

```bash
python scripts/email_marketing_skill.py setup

python scripts/email_marketing_skill.py preview-campaign \
  --audience-file examples/demo-campaign/audience.csv \
  --campaign-brief examples/demo-campaign/campaign-brief.md

python scripts/email_marketing_skill.py send-campaign \
  --preview-file "C:\\path\\to\\preview-xxxx.json"
```

## Safety Defaults

- `send-campaign` only accepts preview artifacts
- blocks sends when consent is unknown or unsubscribed
- blocks sends when unsubscribe information is missing
- blocks suppressed addresses
- caps one batch at `100`
- enforces a default weekday send window
- only treats a send as fully successful when SMTP acceptance and IMAP sent-folder verification both pass

## Knowledge Layers

Knowledge resolves in this order:

1. package starter knowledge
2. user-local knowledge
3. workspace override knowledge
4. campaign brief
5. row-level audience fields

Default categories:

- `brand.md`
- `product.md`
- `audience.md`
- `templates.md`
- `send-policy.md`
- `retrospective.md`

## Validation

```bash
python -m unittest discover -s tests -p "test_*.py"
python scripts/email_marketing_skill.py show-config
python scripts/email_marketing_skill.py show-knowledge
```

See [INSTALL.md](./INSTALL.md) for the full setup guide and [docs/architecture.md](./docs/architecture.md) for the system shape.
