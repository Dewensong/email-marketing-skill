# Architecture

`email-marketing-skill` is intentionally small, local-first, and easy to audit.

## System shape

```text
setup -> validate -> preview -> review -> send -> verify -> report
```

## Product layers

### Sender Config

Keeps SMTP and optional IMAP settings plus shared defaults like timezone and unsubscribe URL.

### Knowledge Layers

Effective knowledge resolves in this order:

1. package starter knowledge
2. user-local editable knowledge
3. workspace override knowledge
4. campaign brief
5. row-level audience fields

### Campaign Lifecycle

- `validate-audience`: normalize recipients and surface consent risk
- `preview-campaign`: generate a stable preview artifact with rendered subject/body
- `send-campaign`: send only the approved artifact
- `campaign-report`: turn the run report into a lightweight retrospective

## Local tooling responsibilities

- `setup_command`: scaffold config, knowledge, suppression list, and examples
- `normalize_audience`: read supported audience formats and normalize aliases
- `resolve_knowledge`: calculate the effective source per knowledge category
- `preview_recipient`: combine knowledge, brief, and row fields into sendable content
- `send_campaign`: apply safety guards, send SMTP messages, and optionally verify IMAP sent-folder state
- `campaign_report`: produce a retrospective stub from the run report

## Stable output contract

### Repo-level

- `SKILL.md`
- `README.md`
- `README_EN.md`
- `INSTALL.md`
- `docs/`
- `examples/`
- `assets/`
- `scripts/`
- `tests/`
- `knowledge/`

### Runtime-level

- `sender-config.json`
- `suppression-list.json`
- `campaign-log.json`
- `knowledge/*.md`
- `previews/preview-<campaign_id>.json`
- `campaign-runs/<campaign_id>.json`
- `campaign-runs/retrospective-<run_id>.md`
