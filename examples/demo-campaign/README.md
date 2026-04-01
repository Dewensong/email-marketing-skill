# Demo Campaign

This folder gives you the smallest realistic flow for the skill:

1. validate the audience
2. preview the campaign artifact
3. review the generated email
4. send the approved preview file
5. write a retrospective

## Files

- `audience.csv`: one send-ready example row
- `campaign-brief.md`: campaign context for subject/body generation

## Try it

```bash
python scripts/email_marketing_skill.py validate-audience \
  --audience-file examples/demo-campaign/audience.csv

python scripts/email_marketing_skill.py preview-campaign \
  --audience-file examples/demo-campaign/audience.csv \
  --campaign-brief examples/demo-campaign/campaign-brief.md
```
