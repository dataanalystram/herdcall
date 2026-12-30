# HerdCall — facts register (Phase 1)

Rule: every number or legal claim used in the product, README, video or Devpost text appears here with a
primary-source URL and a quote that was **fetched and read** (not a search snippet). Anything not here is not claimed.
Fetched 30 Dec 2026 unless noted.

## Problem / impact numbers

| # | Claim we use | Source (fetched) | Exact quote | Notes |
|---|---|---|---|---|
| F1 | 924 antibiotic-residue non-compliances in Irish cow milk tests over 2022–2023 | Irish Examiner, 9 Jul 2025, reporting the EU DG SANTE audit (Jan–Feb 2025) https://www.irishexaminer.com/farming/arid-41666378.html | "Over the two years, 516,574 tests for antibiotic residues resulted in 924 non-compliances." | Milk-purchaser inhibitor tests reported by DAFM to the auditors (2022 + 2023). Say "924 failed antibiotic tests in two years", not "924 farms". Same article: "The responsible farmer is charged the cost of the milk disposed of" and "Reinforced control (testing each collection) is put in place for at least 30 days." |
| F2 | 102,564 farms in Ireland keep cattle (2023) | CSO Farm Structure Survey 2023 — Livestock https://www.cso.ie/en/releasesandpublications/ep/p-fss/farmstructuresurvey2023/livestock | "Since 2013, the number of farms with Cattle fell by 8,756 to 102,564 farms (-7.9%)." | 16,844 farms with dairy cows (CSO table 6.1). |
| F3 | 2,283,107 calves born/registered in Ireland in 2025 | DAFM AIM Bovine Statistics Report 2025 (PDF, 64 pp) https://assets.gov.ie/static/documents/afbcb1f6/AIM_Stats_Report_2025.pdf — copy at web/downloads/aim2025.pdf | Total row of the calf-birth tables: "2,283,107" (pp. 8–12, monthly/county totals) | Each one starts a 20-day tag and 27-day register clock (see L1–L3). |
| F4 | Dairy farmers average 74 hours/week in Feb–Mar (spring calving) | Teagasc, 15 Jan 2025 https://teagasc.ie/news--events/daily/reducing-spring-workload-pressures-on-dairy-farms (also Agriland 30 Jan 2025) | "The average farmer started at 6.34am and finished at 18.55pm, adding up to an average of 74 hours worked per week." | n=53 Teagasc/Aurivo farms, spring 2024, excl. night checks. |

## Law and rules (what the engine computes)

| # | Rule | Source | Quote | How HerdCall uses it |
|---|---|---|---|---|
| L1 | S.I. No. 77/2009 is revoked | Irish Statute Book amendment table https://www.irishstatutebook.ie/eli/isbc/si2009_51-100.html | S.I. 77/2009 revoked by S.I. No. 254/2023 reg. 41(d), 13 May 2023 | Never cite 77/2009. |
| L2 | Bovine: tag within 20 days of birth, or before leaving the holding of birth if sooner; birth info within 7 days (clock may start at tagging) | S.I. No. 254/2023 https://www.irishstatutebook.ie/eli/2023/si/254/made/en/print ; Commission Delegated Reg. (EU) 2019/2035 / Impl. Reg. (EU) 2021/520 Arts 3, 13 https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32021R0520 | "(a) for Article 3, the deadline is 7 days, and (b) for Article 13, the deadline is 20 days or on leaving the establishment of birth, if that date is earlier" | `tag_by = birth + 20 days` (or the planned move date if earlier). |
| L3 | Register within 27 days of birth | DAFM calf registration service https://www.gov.ie/en/department-of-agriculture-food-and-the-marine/services/calf-reg-app | "the animal must be registered within 27 days of its birth" | `register_by = min(birth + 27, tagged_on + 7)` — conservative reading of L2+L3, documented as such. |
| L4 | Medicine records (owners/keepers of food-producing animals) must include: date of first administration; product name; quantity; supplier name + address; evidence of acquisition; animal ID; prescribing vet name + contact; **withdrawal period even if zero**; **duration of treatment**; kept ≥5 years | Regulation (EU) 2019/6, Art. 108(2) and 108(5), EUR-Lex https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32019R0006 (fetched in full) | "(h) withdrawal period even if such period is zero; (i) duration of treatment." … "for a period of at least five years" | Record schema has every Art 108 field; supplier & evidence optional on the call, flagged "to complete" on the dashboard. |
| L5 | Record the withdrawal **end date**, not the number of days | Bord Bia audit guidance https://www.bordbia.ie/farmers-growers/prices-markets/agri-market-insights/helping-you-prepare-for-your-bord-bia-audit | "A common mistake is to insert the number of withdrawal days instead of date of end of withdrawal period" | Register stores and shows `meat_clear_on` / `milk_clear_at` dates. |
| L6 | DAFM remedy-register fields incl. person who administered, date withdrawal expires | DAFM https://www.gov.ie/en/department-of-agriculture-food-and-the-marine/publications/veterinary-medicines-storage-record-keeping-disposal/ | "date of expiry of withdrawal period", "person who administered" | Captured on the call. |
| L7 | Milk can fail screening even after the label withdrawal | HPRA, Using antibiotics in dairy cows https://www.hpra.ie/regulation/veterinary-medicines/care-in-use-of-veterinary-medicines/use-of-antibiotics-in-dairy-cows | "This could lead to milk failing routine screening even when the farmer has followed the recommended withdrawal period" | HerdCall never says milk is "safe": it says "that's the label date — test her before her milk goes back in the tank." |
| L8 | Withdrawal periods per product | HPRA SPC section 3.12 per product (11 PDFs), URLs in herdcall/data/medicines.json | per-product | Only source of withdrawal numbers; LLM never sees them. |

## Twilio Conversation Relay facts we rely on
Docs fetched 30 Dec 2026: https://www.twilio.com/docs/voice/conversationrelay/websocket-messages , /best-practices, /onboarding, TwiML noun https://www.twilio.com/docs/voice/twiml/connect/conversationrelay
- Inbound messages: setup (sessionId, callSid, from, to, direction, customParameters, …), prompt {voicePrompt, lang, last}, interrupt {utteranceUntilInterrupt, durationUntilInterruptMs}, dtmf {digit}, info, error {description}.
- Outbound: text {token, last, lang?, interruptible?, preemptible?}; end {handoffData}; also play, sendDigits, language. Unknown fields → error 64107; repeated malformed → socket closed.
- No prompt is sent on caller silence → the app runs its own silence timer.
- `end` with handoffData returns control to TwiML: `<Connect action>` receives `HandoffData`.
- Trial accounts cannot use Conversation Relay (needs upgrade + AI/ML addendum) — see docs/COMPLIANCE.md R9/R20.

## UNVERIFIED / not used
- "Spell out Doctor" for TTS: best-practice page advises normalising abbreviations; we apply it generally (Dr. → Doctor).
- Any claim about time saved per record on real farms: only measured in our simulator (`seconds_to_record`), never claimed for real farms.
