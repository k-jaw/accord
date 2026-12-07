"""Reproducible synthetic fixtures. No model or network required."""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def generate():
    policy = json.loads((ROOT / 'data/policy.json').read_text())
    output = ROOT / 'data/synthetic'
    output.mkdir(exist_ok=True)
    (output/'corporate-procurement-policy.md').write_text(
        '# Standard Corporate Procurement Policy\n\nFictional demonstration policy. Version procurement-2026.1.\n\n' +
        '\n\n'.join(f"## {r['id']} — {r['title']}\n\n{r['text']}" for r in policy['rules']))
    template = '''# {vendor} — Statement of Work

Synthetic demonstration contract. Scenario: {scenario}.
Customer: Northstar Operations LLC. Vendor: {vendor}.
Contract value: USD 100,000. Term: 1 January – 30 June 2027.
Scope: Build and support a customer analytics integration.

## 1. Liability and indemnification
{indemnity}

## 2. Governing law and intellectual property
This agreement is governed by Delaware law.
Vendor assigns all rights in bespoke deliverables to Customer. Background IP is identified in an attached register and licensed perpetually to Customer for use with the deliverables.

## 3. Fees and invoicing
All accepted invoices are payable Net 45 after receipt.
Professional services rate: USD 180 per hour.
{payment}

## 4. Milestone schedule
| Milestone | Contract value | Payment trigger |
| --- | --- | --- |
| Design | 20% | Written Customer acceptance |
| Delivery | 50% | Written Customer acceptance |
| Handover | 30% | Written Customer acceptance |
Payment for every milestone requires written Customer acceptance.

## 5. Data protection
{privacy}

## 6. Security assurance
Vendor shall provide a current SOC 2 Type II report before onboarding for Customer review.
'''
    baseline = {
        'indemnity': "Vendor indemnification for IP infringement, confidentiality breaches, and data protection claims is uncapped. The general liability cap explicitly excludes these obligations.",
        'payment': 'The milestone schedule follows the same Net 45 terms.',
        'privacy': 'Before processing personal data, the parties shall execute a signed DPA. All personal data hosting is restricted to the EEA. Subprocessors require prior written Customer approval.'}
    scenarios = [
        ('clean', 'Aster Cloud Services', {}),
        ('indemnification-cap', 'Summit Digital', {'indemnity': 'Vendor indemnification for IP infringement, confidentiality breaches, and data protection claims is capped at USD 25,000. This cap applies to all indemnification obligations.'}),
        ('payment-conflict', 'Meridian Systems', {'payment': 'Notwithstanding the invoice terms, milestone invoices are payable Net 15 after receipt.'}),
        ('privacy-gap', 'Harbor Analytics', {'privacy': 'Vendor processes personal data without a DPA. Personal data may be hosted worldwide. Vendor may appoint subprocessors without Customer approval.'}),
    ]
    for scenario, vendor, changes in scenarios:
        (output/f'sow-{scenario}.md').write_text(template.format(vendor=vendor, scenario=scenario, **(baseline | changes)))

if __name__ == '__main__':
    generate()
