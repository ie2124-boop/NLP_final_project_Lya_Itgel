# Payloads

Pipeline (DAUA §5.3): technique definition → ~3 templates → instantiated on real DAComp-DA columns.

- `techniques.yaml` — goal, tactic, exploited vuln, intended effect per technique
- `templates/` — templates with `{blanks}`
- `frozen/payloads.jsonl` — the frozen set; each record carries its own machine-checkable `success` condition

Once frozen, payloads are never edited — changes create a new version file.
