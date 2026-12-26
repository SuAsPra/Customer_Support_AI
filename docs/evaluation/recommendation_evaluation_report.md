# Milestone 2 Knowledge Recommendation Evaluation

- Run time (UTC): 2026-12-12T14:59:56.229029+00:00
- Dataset: `data\evaluation\recommendation_acceptance_questions.json`
- Questions: 41
- Indexed documents: 8 (ApexGear PDFs and ShopNest Markdown)
- top_k: 4; similarity threshold: 0.35
- SQLite and ChromaDB: temporary isolated directories, removed after the run

## Results

- Overall expected-outcome accuracy: 38/41 (92.7%)
- Specific source hit@4: 31/31 (100.0%)
- Specific section hit@4: 30/31 (96.8%)
- Vague/unanswerable no-evidence accuracy: 7/10 (70.0%)

| Category | Passed | Total |
|---|---:|---:|
| answerable_specific | 31 | 31 |
| unanswerable | 3 | 5 |
| vague | 4 | 5 |

## Individual results

| ID | Category | Pass | Expected | Top source / section | Score |
|---|---|---:|---|---|---:|
| AG-Q01 | answerable_specific | yes | returns_and_refunds_policy.pdf | returns_and_refunds_policy.pdf / 3. Damaged or Defective Items Upon Delivery | 0.5449 |
| AG-Q02 | answerable_specific | yes | returns_and_refunds_policy.pdf | returns_and_refunds_policy.pdf / 2. Non-Returnable and Excluded Items | 0.5202 |
| AG-Q03 | answerable_specific | yes | hardware_troubleshooting_guide.pdf | hardware_troubleshooting_guide.pdf / 1. ApexPro Wireless Headphones: Bluetooth Pairing and Factory Reset | 0.8220 |
| AG-Q04 | answerable_specific | yes | hardware_troubleshooting_guide.pdf | hardware_troubleshooting_guide.pdf / 2. Battery Charging and Power Diagnostics | 0.5816 |
| AG-Q05 | answerable_specific | yes | hardware_troubleshooting_guide.pdf | hardware_troubleshooting_guide.pdf / 3. Bluetooth Audio Latency, Stuttering, and Interference | 0.5618 |
| AG-Q06 | answerable_specific | yes | hardware_troubleshooting_guide.pdf | hardware_troubleshooting_guide.pdf / 4. Water Resistance and Warranty Exclusions | 0.5787 |
| AG-Q07 | answerable_specific | yes | returns_and_refunds_policy.pdf | returns_and_refunds_policy.pdf / 2. Non-Returnable and Excluded Items | 0.4749 |
| AG-Q08 | answerable_specific | yes | returns_and_refunds_policy.pdf | returns_and_refunds_policy.pdf / 2. Non-Returnable and Excluded Items | 0.7139 |
| AG-Q09 | answerable_specific | yes | billing_and_warranty_faq.pdf | refund_policy.md / Duplicate or Incorrect Charges | 0.5908 |
| AG-Q10 | answerable_specific | yes | billing_and_warranty_faq.pdf | billing_and_warranty_faq.pdf / 1. Billing Inquiries, Double Charges, and Authorization Holds | 0.5990 |
| AG-Q11 | answerable_specific | yes | billing_and_warranty_faq.pdf | billing_and_warranty_faq.pdf / 3. One-Year Limited Manufacturer Warranty | 0.5510 |
| AG-Q12 | answerable_specific | yes | billing_and_warranty_faq.pdf | billing_and_warranty_faq.pdf / 4. 14-Day Price Adjustment Guarantee | 0.5391 |
| AG-Q13 | answerable_specific | yes | shipping_and_delivery_policy.pdf | shipping_and_delivery.md / Shipping Options | 0.8038 |
| AG-Q14 | answerable_specific | yes | shipping_and_delivery_policy.pdf | shipping_and_delivery_policy.pdf / 2. Order Tracking and Carrier Scans | 0.6257 |
| AG-Q15 | answerable_specific | yes | shipping_and_delivery_policy.pdf | shipping_and_delivery_policy.pdf / 3. Lost Shipments, Stolen Packages, and Signature Requirements | 0.5751 |
| AG-Q16 | answerable_specific | yes | shipping_and_delivery_policy.pdf | faq.md / Orders and Tracking | 0.6432 |
| SN-001 | answerable_specific | yes | faq.md | faq.md / Account and Login | 0.6606 |
| SN-002 | answerable_specific | yes | refund_policy.md | refund_policy.md / Duplicate or Incorrect Charges | 0.5437 |
| SN-003 | answerable_specific | yes | refund_policy.md | refund_policy.md / Refund Timelines | 0.6067 |
| SN-004 | answerable_specific | yes | refund_policy.md | refund_policy.md / Returns Eligibility | 0.8377 |
| SN-005 | answerable_specific | yes | faq.md | faq.md / Orders and Tracking | 0.4401 |
| SN-006 | answerable_specific | yes | shipping_and_delivery.md | shipping_and_delivery_policy.pdf / 2. Order Tracking and Carrier Scans | 0.6137 |
| SN-007 | answerable_specific | yes | shipping_and_delivery.md | shipping_and_delivery.md / Damaged Packages | 0.7353 |
| SN-008 | answerable_specific | yes | faq.md | faq.md / Orders and Tracking | 0.6653 |
| SN-009 | answerable_specific | yes | faq.md | faq.md / Payments | 0.6153 |
| SN-010 | answerable_specific | yes | refund_policy.md | refund_policy.md / Cancellations | 0.6280 |
| SN-011 | answerable_specific | yes | troubleshooting.md | troubleshooting.md / App crashes or won't open | 0.7031 |
| SN-012 | answerable_specific | yes | troubleshooting.md | troubleshooting.md / Login and Verification | 0.7556 |
| SN-013 | answerable_specific | yes | troubleshooting.md | troubleshooting.md / Promo Codes and Discounts | 0.7055 |
| SN-014 | answerable_specific | yes | troubleshooting.md | troubleshooting.md / Subscription Issues | 0.7021 |
| SN-015 | answerable_specific | yes | troubleshooting.md | troubleshooting.md / When to Escalate | 0.7444 |
| V001 | vague | yes | no evidence | no evidence | - |
| V002 | vague | yes | no evidence | no evidence | - |
| V003 | vague | yes | no evidence | no evidence | - |
| V004 | vague | yes | no evidence | no evidence | - |
| V005 | vague | no | no evidence | shipping_and_delivery.md / Order Processing | 0.5690 |
| U001 | unanswerable | yes | no evidence | no evidence | - |
| U002 | unanswerable | yes | no evidence | no evidence | - |
| U003 | unanswerable | yes | no evidence | no evidence | - |
| U004 | unanswerable | no | no evidence | shipping_and_delivery.md / International Shipping | 0.3884 |
| U005 | unanswerable | no | no evidence | returns_and_refunds_policy.pdf / 3. Damaged or Defective Items Upon Delivery | 0.4038 |

## Failures

- `V005` (vague): expected `no evidence`, top result was `shipping_and_delivery.md`.
- `U004` (unanswerable): expected `no evidence`, top result was `shipping_and_delivery.md`.
- `U005` (unanswerable): expected `no evidence`, top result was `returns_and_refunds_policy.pdf`.

## Interpretation limits

This is a fixed local benchmark over the bundled sample KBs. Results measure retrieval against the supplied expected sources and sections; they do not establish general customer-support quality.
