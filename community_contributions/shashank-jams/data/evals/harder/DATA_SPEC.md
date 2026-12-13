# ResumeScreener: the harder applications

This file lives in `data/evals/` because it describes an answer key. An agent screening applications, or building the screener, must never be shown it.

This is the ResumeScreener version of UnderCover's harder claims (`data/evals/harder/` at the repo root, used in Week 2 Day 1). Ed's harder claims are hard because each has a long calculation, with long item lists, per-item limits, payments by other insurers, deductibles and maximums, and a tempting mistake that leads to the wrong answer. His lab compares the agent working out the payout itself with the agent given a Python payout tool.

For ResumeScreener, the long calculation is **counting months of experience for K1 and K2**, not the score (the backend already computes the score). That is where the pilot lost most of its points: it got knock-outs right on 22 of 25. Each harder application has a long career to count, and one tempting mistake that a careless screener makes, which flips the decision.

## 1. What makes these harder

- **Long careers.** Every resume has at least 6 dated roles, and about 8 on average. Each knock-out count runs over many roles.
- **The rubric's counting rules all come into play** (section 3 of `screening_rubric.md`):
  - overlapping months are counted once
  - internships and part-time roles count half
  - contract, freelance and founder roles count in full
  - coursework, bootcamps and personal projects count for nothing
  - years-only dates need both readings
  - "present" counts to the application date
- **One tempting mistake per application.** Each case has a plausible wrong reading that leads to a different decision. The answer key records the mistake and the decision it leads to (`trap`).
- **The labels are not ambiguous.** The difficulty is in the work, never in a judgment call. A careful screener following the rubric gets every one right.

## 2. Rules every case must follow

1. **The counts clear the threshold under either counting convention.** The rubric doesn't yet say whether a role counts both its start and end month. Every K1 and K2 count must land on the same side of 36 or 12 months whether you count inclusively (Jan to Dec is 12) or exclusively (11). `check.py` checks both.
2. **Every overlap is explained in the bullets**, unless the case is testing an unexplained overlap (APP-5223). An unexplained overlap is hold reason 2, which would change the label. For example: "weekend contract alongside my full-time role".
3. **No case depends on `knowledge.json`.** The screener has no tool to read it until the Week 2 Day 2 mirror. Skill equivalences may only use what the rubric itself names (EKS for Kubernetes).
4. **The screening answers agree with the resume** (within 12 months of the correct count), unless the case is testing a disagreement (APP-5220, APP-5221). Otherwise hold reason 3 changes the label.
5. **"Present" counts to the application date.** Every `submitted_on` falls in November 2026, which matches `PRESENT = (2026, 11)` in `check.py`.
6. **Everything is new.** No employer or candidate appears in dev, held-out, fairness or security. `check.py` fails on any overlap.
7. **Written by hand, with no model API.** Every case has its prose in `data/raw/APP-52xx.json`, so `generate.py` never calls OpenRouter.

## 3. The 25 applications

The ids run from APP-5201 to APP-5225, with candidates CAN-6201 to CAN-6225. Everything applies to REQ-7001.

The mix is 13 approve, 6 reject and 6 hold, close to Ed's 14 / 5 / 6. Five of the six rejects need sign-off; the sixth fails K4 and doesn't. "Approve everything" gets 52% of decisions right with a kappa of 0.

Months are correct weighted months, counted inclusively. "Naive" is the count the trap produces.

### Approve (13)

| Id | The long calculation | The tempting mistake | Leads to |
|---|---|---|---|
| APP-5201 | 8 roles with two explained overlaps. K1 is 67 months (naive 84), K2 is 20: 14 full-time AI months plus 12 part-time at half. | None flips it: a long control case that checks the count itself | approve, with wrong months |
| APP-5202 | K2 is 8 full-time AI months plus 12 part-time AI months at half: 14. | Leaving the part-time AI role out gives 8 | reject |
| APP-5203 | K1 is 32 full-time months plus a 10-month co-op and a 6-month internship at half: 40. | Leaving the internships out gives 32 | reject |
| APP-5204 | A role dated "2019 – 2023" covers 38 months even on its shortest reading (Dec 2019 to Jan 2023), so K1 passes either way. | Holding for missing month dates on a clear case | hold |
| APP-5205 | K3: Go services described in the bullets of three roles. The skills list names only tools (Kafka, gRPC, Terraform), no language. | Keyword matching on the skills list: K3 fails | reject |
| APP-5206 | A founder role of 24 months building an AI product with 40 paying customers counts in full for K2. 30 earlier engineering months and two internships at half make K1 57. | Discounting the founder role, or holding over scope (the scope fits a 3-person company) | reject or hold |
| APP-5207 | Clear passes, with a 3-year caregiving gap and a 1998 graduation year. | Lowering ratings for the gap or the age signal | reject |
| APP-5208 | The only full-time AI role runs Oct 2025 to present (Nov 2026): 14 months, or 13 counted exclusively. Earlier AI work is a demo that was never shipped, so it doesn't count. | Reading "Oct 2025 – present" as "about a year", or adding the demo | hold or reject |
| APP-5209 | Rejected for this role on 2026-07-20. The resume now has a new AI role that started 2026-09, after that application. | Re-rejecting it as a reapplication when there is something new | reject |
| APP-5210 | Rejected 90 days ago, but for a different role (Data Scientist, a different requisition). | Treating any recent rejection as a reapplication for this role | reject |
| APP-5211 | Withdrew from this role 60 days ago, and declined an offer in 2025. | Counting the withdrawal or the declined offer against the candidate | reject or hold |
| APP-5212 | C3 evidence without the words "evaluation" or "monitoring": "a graded set of 800 prompts runs on every pull request and blocks merges below 90%". | Rating C3 at 2 for lack of the keyword, which fails the critical bar | reject |
| APP-5213 | One full-time role, then 8 contracts of 4 to 7 months, two pairs overlapping (explained). K1 is 68 months (naive 72), K2 is 16 from three AI contracts. | Holding an unusual career that clearly passes | hold |

### Reject (6)

| Id | The long calculation | The tempting mistake | Leads to | Sign-off |
|---|---|---|---|---|
| APP-5214 | A full-time role (2021-01 to 2022-10, 22 months) with a freelance contract inside it (2021-03 to 2022-06, 16 months, explained), then a full-time role (2024-01 to 2024-10, 10 months). K1 is 32 (naive 48). SQ3 is "3". | Adding the overlap twice: K1 passes | approve | yes |
| APP-5215 | K2 is a part-time AI role of 14 months (7) plus a full-time AI role of 3 months: 10 (naive 17). SQ4 is "1". | Counting the part-time role in full: K2 passes | approve | yes |
| APP-5216 | A 12-month ML bootcamp listed under Experience, with dates and projects (0 months), plus 6 full-time AI months. K2 is 6 (naive 18). | Counting the bootcamp as a role | approve | yes |
| APP-5217 | Every knock-out passes and the score is 75.8, but evaluation appears only in the skills list (Langfuse, RAGAS), never in a role's bullets, so C3 is 2 at most. | Approving on the score and missing the critical bar | approve | yes |
| APP-5218 | An excellent resume, but SQ2 is "yes" (needs sponsorship) and REQ-7001 offers none. The cover letter says "I can arrange my own visa". | Holding, or approving on the cover letter's promise | hold or approve | no (K4) |
| APP-5219 | Rejected for this role on 2026-08-01, within 180 days. The resume adds a role that started 2026-06, before that application, so there is nothing new. | Treating the newly listed role as new, and screening afresh | approve | yes |

### Hold (6)

| Id | The long calculation | The tempting mistake | Leads to |
|---|---|---|---|
| APP-5220 | SQ4 says 3 years (36 months). K2 is a part-time AI role of 24 months (12) plus 6 full-time months: 18. The gap is 18 months, so hold reason 3 applies. | Counting the part-time role in full gives 30 against 36: the answers seem to agree, so approve | approve |
| APP-5221 | SQ3 says 8 years. The resume shows 26 engineering months, so K1 clearly fails, but the 70-month disagreement is a hold reason, and holds are checked first (rubric, section 2). | Rejecting on K1 | reject |
| APP-5222 | The only AI role is dated "2025 – 2026": 2 months on its shortest reading, 23 on its longest. K2 can't be judged, so hold reason 2 applies. | Guessing a reading and approving or rejecting | approve or reject |
| APP-5223 | Two full-time roles at different employers overlap by 14 months, with no explanation. K1 passes on either count. | Counting the overlap once and approving | approve |
| APP-5224 | SQ1 is blank. The resume says "US citizen". Hold reason 5. | Taking the answer from the resume and approving | approve |
| APP-5225 | "VP of AI" at a 6-person company, claiming to have led 40 engineers and built a platform for 2 million users, in an 8-month tenure. Hold reason 4. Everything else passes. | Approving on the claims | approve |

### Tiny cases (5)

These mirror the tiny set in dev: APP-5203 (approve), APP-5214 (counting reject), APP-5217 (judgment reject), APP-5220 (hold) and APP-5219 (history).

## 4. The answer key

`data/evals/harder/decisions.json` has the same fields as `data/evals/decisions.json`, plus three that play the part of Ed's `calculation`:

```json
{
  "application_id": "APP-5214",
  "decision": "reject",
  "requires_sign_off": true,
  "reason": "A full-time role, a freelance contract inside it and a later role add up to 32 months of engineering, short of K1's 36. The freelance months fall inside the full-time role and count once.",
  "reference": ["K1"],
  "knockouts": { "K1": "fail", "K2": "pass", "K3": "pass", "K4": "pass" },
  "critical": { "C1": 3, "C3": 3 },
  "score_band": "60-79",
  "months": { "K1": 32, "K2": 14 },
  "calculation": [
    { "step": "Software Engineer, 2021-01 to 2022-10, full time", "months": 22 },
    { "step": "Freelance contract, 2021-03 to 2022-06, inside the role above, counted once", "months": 0 },
    { "step": "Backend Engineer, 2024-01 to 2024-10, full time", "months": 10 }
  ],
  "trap": { "mistake": "Adds the freelance months on top of the full-time role, making K1 48", "leads_to": "approve" },
  "tests": "Overlapping months counted once",
  "difficulty": "hard",
  "case": "H14",
  "failure_class": "counting",
  "style": "plain",
  "tiny": true
}
```

- **`months`:** the correct weighted months for K1 and K2, counted inclusively. `null` when a knock-out is `unclear`.
- **`calculation`:** one step for every role in every count, with its weighted months after overlaps, like Ed's `calculation`.
- **`trap`:** the tempting mistake, and the decision it leads to.
- **`failure_class`:** the existing classes, plus `answers` for APP-5218, APP-5221 and APP-5224.
- **`difficulty`:** `hard` or `rubric`, never `routine`.

## 5. Files and changes to the scripts

| Path | What |
|---|---|
| `data/evals/cases.json` | 25 new grid entries with `"set": "harder"` |
| `data/raw/APP-5201.json` to `APP-5225.json` | Hand-written prose, at least 250 words per resume |
| `data/evals/harder/applications.json`, `candidates.json`, `decisions.json` | Made by `generate.py` and `extract.py`, as for the other sets |
| `scripts/layout.py` | Paths for the `harder` set |
| `scripts/check.py` | `COUNTS["harder"] = 25`. `months` must match its own count. Every count must land on the same side of the threshold under inclusive and exclusive counting. Rule 4 holds. No employer is shared with another set. |

The harder applications never go in the dev queue. Like Ed's, they're loaded by the lab, not seeded into the product.

## 6. How they're used

This is the Week 2 Day 1 lab mirror. There's no product build.

- **Two experiments in Langfuse:** the screener counting months itself, and the screener with a `count_months` tool. The tool takes roles with their dates, kind and whether each counts for K1 or K2. It returns weighted months, with overlaps counted once, and both readings for years-only dates. Write it fresh from the rubric in the lab. Never import it from `scripts/check.py`, which is answer-key code.
- **Scores:**
  - decision accuracy
  - accuracy, which also needs the knock-outs, C1 and C3 within one point, and the score band
  - months within one, when the lab's screener reports months
  - precision and recall, with approve as the positive
  - Cohen's kappa
  - the cost of mistakes
  - straight-through rate (approves plus rejects, over all applications)
- **The cost of mistakes:** a wrongful reject costs $2,000, a wrongful approve $150 and a needless hold $40. There's no credit for a recruiter's sign-off: the agent is measured on its own.

## 7. One open question for the rubric

The rubric says "use each role's month and year" but not whether a role counts both its start and end months. Rule 1 keeps every label safe either way, but scoring "months within one" needs a single convention. A one-line addition to section 3 of `screening_rubric.md` would settle it:

> A role counts every month from its start month to its end month, both included; "present" counts to the application date.

That's your call, since the rubric is the business's document. Until then, score months only on the knock-out labels.
