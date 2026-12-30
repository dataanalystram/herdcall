# Prior art and rivals (Phase 1)

Fetched 30 Dec 2026. Purpose: know what judges will compare HerdCall to, and beat it on the criteria
(Technological Implementation is tie-break #1).

## Same hackathon (Twilio Voice AI Hackathon 2027, Track 1)

| Project | What it is | Strengths we must match or beat | Source |
|---|---|---|---|
| **Pawline** (strongest seen) | After-hours pet-poison triage on Conversation Relay; deterministic mg/kg toxin maths for 12 toxins | Barge-in rollback using `utteranceUntilInterrupt`; revisions ("Rev 1 → Rev 2") with field diffs; silence check-ins; press-1 ER vet **whisper** bridge (`<Connect action>` → `<Dial><Number url=whisper>` + `<Gather numDigits=1>`); latency waterfall (TTFT/tool/turn p50/p95); `/api/preflight`; error-frame recovery; multi-LLM with zero-key mock; 691 tests (444 pytest + 247 Vitest) | https://devpost.com/software/pawline |
| Sari | Vet-clinic receptionist (EN/ID), books against a real schedule | Sentence-by-sentence streaming; interruptions keep only what was heard; spoken filler during lookups; second Gemini model if first hasn't answered in 2.5 s; read-back before booking; 118 offline checks | https://devpost.com/software/sari-6ozep4 |
| Dalali | Calls traders to get quotes for a buyer (Kenya) | Silence prompts at ~6 s and ~12 s; DTMF fallback; SMS summary; calls back if you hang up | https://devpost.com/software/dalali |
| DispatchRelay | Field-service emergency dispatch | `end` + `handoffData` to a human supervisor | https://devpost.com/software/dispatchrelay |
| AEGIS-RELAY | Municipal emergencies | Barge-in memory repair, slot filling, SMS receipts, bilingual | https://devpost.com/software/aegis-relay-twilio-conversationrelay-voice-ai-hotline |
| PickVoice, Bhav Bolo | (from previous worker's notes) confirm-before-write + DTMF 1/2 + live dashboard; farmers + CR + Gemini | — | herdcall-progress.md (earlier fetch) |

Pattern: most entries are receptionists / dispatch / triage. **None we found is a records line for livestock
farmers with regulation-grade output** (Art 108 register, AIM deadlines). That is HerdCall's innovation lane.

## Past winners
- ARC Line (CodeTV × Twilio hotline challenge, winner Dec 2025): one number, DTMF 1–5 to pick hotlines, CR + ElevenLabs. https://jasonrundell.com/projects/arcline-twilio-hackathon — lesson: a delightful, clearly scoped call experience wins over feature lists.

## Commercial voice record-keeping for farmers
Herdi, CattleOS (Cooper), TalkToHerd, 1Farm, Herd Advisor, AgriWebb Farm Diary (previous worker's fetches): all are
**smartphone apps** that need an app, a login and usually data signal; most confirm before saving.
HerdCall's difference: any phone, no app, no data signal needed in the shed, deterministic withdrawal dates from the
Irish SPC, and a 7 am outbound call with the day's legal deadlines.

## What HerdCall does that Pawline does not (our edge)
1. Writes a **legal record** (EU 2019/6 Art 108 fields + DAFM fields) from speech, with explicit confirm (say yes or press 1).
2. **Outbound** morning brief call driven by computed legal deadlines (S.I. 254/2023 tag/register clocks).
3. Spoken-number robustness tested adversarially ("fifty-two" vs "five two", "twenty mils… no, thirty").
4. Exact-protocol Conversation Relay simulator in the browser so judges can try it with no phone.
