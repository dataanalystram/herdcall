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


## Originality check — 30 Dec 2026 (second pass, fetched)

### Closest rival: CabLine Voice AI (same hackathon, Track 1)
https://github.com/seb8rx/cabline-voice-ai (README fetched 30 Dec; 2 commits, MIT, Node/TS + React 19).
Spray-compliance records by phone for tractor operators on Conversation Relay: deterministic wind/buffer/
tank-mix rules, confirm then "lock an audit-ready compliance certificate", optional SMS summary, live dashboard
with paddock map + wind-drift cone, live Conversation Relay JSON inspector, browser simulator with 4 scenarios,
printable certificate, `X-Twilio-Signature` check, barge-in history truncation via `utteranceUntilInterrupt`.
**Overlap with HerdCall:** farm records by phone, confirm-before-save, SMS receipt, protocol log, browser simulator.
These are now table stakes, not differentiators. We must not lead the pitch with them.

### Other farm entries seen (same hackathon or recent)
| Project | What it does | Source |
|---|---|---|
| NAQAH | Camel ranch: scheduler calls the worker (OpenAI Realtime), read-back + explicit yes, then calls the owner with a summary at the owner's time | https://github.com/justAbdulaziz10/Naqah |
| HerdRelay | Sensor alert → one approved outbound call to a caretaker, records the answer incl. "I can't tell yet" | https://devpost.com/software/herdrelay |
| Bhav Bolo | Mandi prices + weather by phone (Hindi/Marathi/English), CR + Gemini | https://github.com/yugrajmangate-dev/bhav-bolo |
| Sow Clock hotline | Frost dates + planting calendar by phone, remembers crops, tells what is due in 2 weeks | https://github.com/wbavon/sow-clock-hotline |
| Field voice desk | Caller names a lot + what they saw; read-back, weather, note written | https://github.com/TCHRBuchholz/field-voice-desk |

### Commercial
- **Herdwatch Herdi** (Irish): AI assistant inside the Herdwatch app; current page says you *type* questions
  (https://herdwatch.com/herd-intelligence/); spoken record entry announced May 2025 (Farmers Journal) but not
  described on current pages. App + login required.
- **Tellia** (US/FR, $5m pre-seed Sept 2026): call/text/WhatsApp → structured field records, mostly crops/agronomy,
  VAPI-based (https://www.tellia.com/, https://dashboard.tell-ia.com/legal/ai-features). No legal remedy register,
  no withdrawal-date engine, no regulatory deadline countdowns found on its pages.
- AgriWebb Farm Diary (dictated notes → draft records), Herd NZ etc.: smartphone apps.

### Where HerdCall is different (lead the pitch with these, in this order)
1. **It calls you first.** 7 am outbound brief computed from law: calf tag/register countdowns (S.I. 254/2023),
   milk/meat withdrawal end dates today. NAQAH calls the *owner* with a worker summary; Sow Clock is inbound
   advice. No rival found calls the farmer with *legal deadlines*.
2. **Legal remedy register** with every EU 2019/6 Art 108 field + DAFM fields, withdrawal END dates computed from
   a cited HPRA SPC table (section 3.12, 11 products), "even if zero", revisions never overwrite. CabLine's
   certificate is spray-specific; Tellia structures notes but has no medicine-law engine.
3. **Inspection-ready audit pack**: one click → PDF laid out for a Bord Bia / DAFM inspection (remedy register,
   withdrawal calendar, calf registration timeliness, revision trail).
4. **Vet hand-off with whisper**: the vet hears a 10-second summary and presses 1 before being bridged.
5. Milk wording discipline (HPRA: tests can be stricter than the label) — never says "safe".
Pitch line: *"CabLine logs what you did. HerdCall rings you at 7 with what the law needs from you today — and hands
the inspector a finished register."*
