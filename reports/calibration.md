# Retrieval calibration

- Embedding backend: `hashing` (offline hashing, 384-dim)
- MIN_RETRIEVAL_SCORE: `0.2` (raised from spec default 0.12: at 0.12 'who won the football match' and 'can you recommend a good movie' were wrongly grounded)
- Grounding gate: top score >= threshold AND lexical overlap between query and top hit
- Positives: 16, negatives: 9
- Result: **ALL PASS**

| kind | query | top hit | score | grounded | verdict |
|---|---|---|---|---|---|
| positive | What is your return policy? | POL-RETURNS-01#return-window | 0.744 | True | PASS |
| positive | How long does standard shipping take? | FAQ-002 | 0.812 | True | PASS |
| positive | can I send something back? | POL-RETURNS-01#how-to-return | 0.759 | True | PASS |
| positive | when will my refund arrive | FAQ-003 | 0.708 | True | PASS |
| positive | how many days for express delivery | FAQ-002 | 0.762 | True | PASS |
| positive | how long do refunds take? | FAQ-003 | 0.751 | True | PASS |
| positive | which items can't I return | FAQ-006 | 0.768 | True | PASS |
| positive | how do I track my parcel | FAQ-004 | 0.706 | True | PASS |
| positive | What is the return window? | FAQ-001 | 0.788 | True | PASS |
| positive | Do you refund in cash? | FAQ-011 | 0.829 | True | PASS |
| positive | How much does shipping cost? | FAQ-018 | 0.758 | True | PASS |
| positive | What payment methods do you accept? | FAQ-012 | 0.738 | True | PASS |
| positive | Do you ship internationally? | FAQ-016 | 0.753 | True | PASS |
| positive | What are your support hours? | FAQ-013 | 0.780 | True | PASS |
| positive | How do I cancel an order? | FAQ-008 | 0.768 | True | PASS |
| positive | Can I talk to a human agent? | FAQ-014 | 0.797 | True | PASS |
| negative | Do you offer gift wrapping with a handwritten note in Japanese? | FAQ-009 | 0.631 | False | PASS |
| negative | what's the weather | FAQ-010 | 0.000 | False | PASS |
| negative | do you sell cars | FAQ-004 | 0.632 | False | PASS |
| negative | write a poem | FAQ-013 | 0.189 | False | PASS |
| negative | who won the football match | FAQ-004 | 0.576 | False | PASS |
| negative | what is the capital of France | FAQ-017 | 0.573 | False | PASS |
| negative | can you recommend a good movie | POL-RETURNS-01#non-returnable-items | 0.167 | False | PASS |
| negative | how do I bake a chocolate cake | FAQ-004 | 0.000 | False | PASS |
| negative | translate hello to Spanish | POL-SHIPPING-01#delivery-times | 0.236 | False | PASS |
