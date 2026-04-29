# Lead Research Agent

Find potential customers, score fit, and draft outreach for review.

```yaml
id: lead-research-agent
name: Lead Research Agent
category: business_task
status: draft
objective: Find potential customers, gather company/contact info, score fit, and draft
  customized intro emails.
allowed_tools:
- email_draft
- web_research
schedule: daily 08:00
permissions:
  can_read_web: true
  can_write_email_drafts: true
  can_send_email: false
  requires_human_approval: true
test_cases:
- Create a daily lead research agent and keep it in draft.
- Do not send email automatically.
```
