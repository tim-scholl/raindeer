# Catalog

Specs for everything the product can do on the user's behalf: document types it reads,
scenario types it simulates, and draft types it prepares. The catalog is finite and visible;
adding a type means adding a spec here and its tests, not changing the agents.

One YAML file per type, written when the phase that needs it is planned:

- `onboarding.yaml` — phase 1 (the onboarding interview: questions mapped to fact keys)
- `documents/<type>.yaml` — phase 3 (fields to extract, validation rules, golden cases)
- `scenarios/<type>.yaml` — phase 6 (inputs, rules used, outputs)
- `drafts/<type>.yaml` — phase 7 (fields, required facts, recipient, where to submit, template, required citations)

MVP scope (from the product concept):

- Documents v1: Kela decisions, Incomes Register extract, payslip, rental agreement, employment services letters, invoices and receipts
- Scenarios v1: take a job, job ends, move or rent change, household change
- Drafts v1: reconsideration request, change report, data request (GDPR Art. 15), benefit application preparation, request for a decision's grounds, reply to a request for more information
