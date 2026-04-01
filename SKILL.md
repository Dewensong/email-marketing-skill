# email-marketing-skill

Equip this skill when you need a reusable, local-first email marketing workflow
that can validate audiences, draft campaign artifacts, and send approved batches
with SMTP plus optional IMAP verification.

## What It Does

- initializes sender config, local knowledge files, suppression lists, and demo inputs
- validates audiences from `txt`, Markdown tables, `csv`, and `json`
- generates preview artifacts before sending anything
- sends only approved preview artifacts with consent, unsubscribe, duplicate-send, and send-window guardrails
- records run reports and writes a lightweight retrospective template after each campaign

## Command Surface

- `setup`
- `show-config`
- `show-knowledge`
- `validate-audience`
- `preview-campaign`
- `send-campaign`
- `campaign-report`

## Operating Rules

1. Prefer local knowledge and local files first.
2. Treat `preview-campaign` as mandatory before `send-campaign`.
3. Block sends when consent is unknown, the address is suppressed, unsubscribe info is missing, or the batch is outside the allowed window unless explicitly overridden.
4. Only treat a send as fully successful when SMTP is accepted and IMAP sent-folder verification passes.

## Output Tone

- clear
- operational
- reusable
- low-hype
