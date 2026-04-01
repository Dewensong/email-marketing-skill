# email-marketing-skill

> A reusable, local-first email marketing skill with preview-first drafting, SMTP sending, optional IMAP verification, and an editable knowledge base.

<p align="center">
  <img src="https://img.shields.io/badge/License-MIT-f1c40f?style=for-the-badge" alt="License MIT" />
  <img src="https://img.shields.io/badge/Python-3.11+-3498db?style=for-the-badge" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Claude%20Code-Skill-8e44ad?style=for-the-badge" alt="Claude Code Skill" />
  <img src="https://img.shields.io/badge/Workflow-Local%20First-16a085?style=for-the-badge" alt="Local First" />
</p>

This project started from a specific in-house email marketer helper, then got rebuilt into a generic open-source skill that keeps the parts that matter:

- preview before send
- editable local knowledge
- SMTP as the default transport
- optional IMAP verification before claiming success
- consent, unsubscribe, suppression, duplicate-send, and send-window guardrails

[安装](#安装) · [使用](#使用) · [知识库](#知识库) · [安全规则](#安全规则) · [架构](./docs/architecture.md) · [Install Guide](./INSTALL.md) · [English](./README_EN.md)

---

## Why This Exists

Most “email marketing prompt packs” stop at drafting copy. Real work usually needs more:

- validate the audience file
- resolve brand/product/context knowledge
- generate a preview artifact that can be reviewed
- send only the approved artifact
- verify delivery state
- leave a run report and a retrospective stub behind

That is the gap this repo fills.

## Design Cues

The current version borrows good product instincts from several places:

- `Postmark Skills`: narrow tool surfaces and safer email operations
- `Customer.io`: draft-first flow and delivery-window thinking
- `listmonk`: clean campaign mental model and lifecycle separation

The implementation here stays local-first and provider-neutral, instead of binding itself to one SaaS platform.

## What You Get

### Commands

- `setup`
- `show-config`
- `show-knowledge`
- `validate-audience`
- `preview-campaign`
- `send-campaign`
- `campaign-report`

### Supported audience inputs

- plain email list in `txt`
- Markdown tables
- `csv`
- `json`

### Stable repo contract

```text
email-marketing-skill/
├── SKILL.md
├── README.md
├── README_EN.md
├── INSTALL.md
├── assets/
├── docs/
├── examples/
├── knowledge/
├── scripts/
└── tests/
```

## 安装

### 作为 Claude Code skill

```bash
mkdir -p .claude/skills
git clone https://github.com/Dewensong/email-marketing-skill .claude/skills/email-marketing-skill
```

### 作为本地 CLI

```bash
git clone https://github.com/Dewensong/email-marketing-skill.git
cd email-marketing-skill
python -m unittest discover -s tests -p "test_*.py"
```

## 使用

### 1. 初始化本地状态

```bash
python scripts/email_marketing_skill.py setup
```

这会生成：

- `sender-config.json`
- `suppression-list.json`
- `campaign-log.json`
- `knowledge/*.md`
- `examples/demo-campaign/*`

### 2. 检查配置

```bash
python scripts/email_marketing_skill.py show-config
python scripts/email_marketing_skill.py show-knowledge
```

### 3. 校验 audience

```bash
python scripts/email_marketing_skill.py validate-audience \
  --audience-file examples/demo-campaign/audience.csv
```

### 4. 生成 preview artifact

```bash
python scripts/email_marketing_skill.py preview-campaign \
  --audience-file examples/demo-campaign/audience.csv \
  --campaign-brief examples/demo-campaign/campaign-brief.md
```

### 5. 发送 approved artifact

```bash
python scripts/email_marketing_skill.py send-campaign \
  --preview-file "C:\\path\\to\\preview-xxxx.json"
```

### 6. 生成复盘

```bash
python scripts/email_marketing_skill.py campaign-report \
  --report-file "C:\\path\\to\\campaign-runs\\<campaign_id>.json"
```

## 知识库

知识优先级固定为：

1. 包内 starter knowledge
2. 用户本地 knowledge
3. workspace override knowledge
4. campaign brief
5. audience row fields

默认分类：

- `brand.md`
- `product.md`
- `audience.md`
- `templates.md`
- `send-policy.md`
- `retrospective.md`

这些文件都故意保持为纯 Markdown，可直接编辑，不要求数据库或在线后台。

## 安全规则

- `send-campaign` 只接受 `preview-campaign` 产出的 artifact
- `consent_status != subscribed` 时禁止发送
- 缺少 `unsubscribe_url` 时禁止发送
- suppression list 命中时禁止发送
- 单批默认上限 `100`
- 默认只允许在工作日 `09:00-17:00` 发送；需要时可显式覆盖
- 只有 `SMTP accepted + IMAP sent-folder verification` 才算完全成功

## Demo

想先看一个最小可运行示例，可以直接打开：

- [examples/demo-campaign/README.md](./examples/demo-campaign/README.md)
- [examples/demo-campaign/audience.csv](./examples/demo-campaign/audience.csv)
- [examples/demo-campaign/campaign-brief.md](./examples/demo-campaign/campaign-brief.md)

## Validation

```bash
python -m unittest discover -s tests -p "test_*.py"
python scripts/email_marketing_skill.py setup
python scripts/email_marketing_skill.py preview-campaign --audience-file examples/demo-campaign/audience.csv --campaign-brief examples/demo-campaign/campaign-brief.md
```

## License

MIT
