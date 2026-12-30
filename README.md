# HerdCall

**The farm register that rings you at seven.** A phone line for Irish dairy and suckler farmers, built on
**Twilio Conversation Relay**. Ring it from any phone with your hands full, say what you gave and to which cow,
and HerdCall works out the withdrawal end dates from the HPRA label, reads them back, and writes the legal
remedy register only when you say yes. At 7 am it rings *you* with what the law needs from you today: calf
tag and registration clocks, and milk and meat withdrawal end dates.

Twilio Voice AI Hackathon 2027 · Track 1 (voice-first agent / phone hotline) · MIT licence

- **Live demo (no sign-up):** https://herdcall.onrender.com — "Try a call in your browser" runs the same dialogue
  code as the phone line, over the same Conversation Relay JSON protocol.
- **Live dashboard:** https://herdcall.onrender.com/app — transcript, protocol log, latency, remedy register, withdrawal calendar.
- **Inspection pack (PDF):** https://herdcall.onrender.com/api/audit-pack.pdf
- **Judges:** see [JUDGES.md](JUDGES.md) for a 3-minute test path. Phone number / call-me: see the status table below.

![Landing page](docs/screens/landing-desktop.png)

![Live dashboard after the 15-second call](docs/screens/dashboard-desktop.png)

## The 15-second call

> **Farmer:** Fifty-two got twenty mils of Pen and Strep, no, thirty.
> **HerdCall:** Thirty mils of Pen and Strep for fifty-two. Her milk stays out of the tank until the Friday evening
> milking. That's the label date, so test her milk before it goes back in. Say yes or press 1 to save.
> **Farmer:** Yes.
> **HerdCall:** Saved. It's in the register.

The row appears on the dashboard within a second, with the withdrawal **end dates** (not day counts) the register needs.

## Why

| Fact | Source |
|---|---|
| 924 failed antibiotic tests in Irish milk over 2022–2023; the farmer pays for the milk disposed of | [Irish Examiner, 9 Jul 2025](https://www.irishexaminer.com/farming/arid-41666378.html) (EU DG SANTE audit) |
| 2,283,107 calves registered in Ireland in 2025, each starting a 20-day tag clock and a 27-day registration clock | [DAFM AIM Bovine Statistics Report 2025](https://assets.gov.ie/static/documents/afbcb1f6/AIM_Stats_Report_2025.pdf); [S.I. No. 254/2023](https://www.irishstatutebook.ie/eli/2023/si/254/made/en/print); [DAFM](https://www.gov.ie/en/department-of-agriculture-food-and-the-marine/services/calf-reg-app) |
| Dairy farmers average 74 hours a week in spring calving | [Teagasc, 15 Jan 2025](https://teagasc.ie/news--events/daily/reducing-spring-workload-pressures-on-dairy-farms) |
| Every remedy given to a food-producing animal must be recorded, withdrawal period "even if such period is zero", kept 5 years | [Regulation (EU) 2019/6 Art 108](https://eur-lex.europa.eu/eli/reg/2019/6/oj) |

Every number is in [research/facts.md](research/facts.md) with a quote from the page it came from.
Competing voice-record products are smartphone apps (see [research/prior-art.md](research/prior-art.md)); HerdCall
needs only a phone call, works on a basic mobile with gloves on, and is the only one we found that *calls the farmer*
on legal deadlines.

## What it does

- **Logs remedies and calvings by voice**, with mid-sentence corrections ("twenty, no, thirty"), and asks
  "injection or spray?" when a brand has both (Engemycin DD injection: milk 96 h, meat 35 days; the spray differs).
- **Confirms before it writes.** Nothing is saved until the caller says yes or presses 1. A later correction
  creates revision 2 and keeps revision 1 (never overwrites).
- **Never calls milk "safe".** It gives the label date and says to test before milk goes back in the tank, because
  HPRA warns milk can fail screening even after the label withdrawal.
- **Answers questions:** "Is 47 clear to sell?", "What's on withdrawal?", "What's due this week?"
- **7 am outbound brief:** only when something is due. Press 1 to repeat, 2 to snooze an hour, or talk back.
- **Vet hand-off:** "put me on to the vet" ends the relay with `handoffData`; Twilio dials the vet, who hears a
  whisper summary and presses 1 to accept.
- **Inspection-ready PDF:** Art 108 register, withdrawal calendar, calf timeliness, revision trail, a "to complete"
  list (supplier, evidence of acquisition) and a signature line.
- **29 cattle products** whose withdrawal periods were read from section 3.12 of each HPRA/EMA SPC PDF
  ([herdcall/data/medicines.json](herdcall/data/medicines.json)). Anything else: "I won't guess a withdrawal, check the label."

## How Conversation Relay is used

| Feature | Where |
|---|---|
| `<Connect action><ConversationRelay>` with en-IE neural voice (Amazon Polly Niamh), Deepgram nova-3 STT (en-GB), farm-word `hints` built from the herd's own cow numbers and product names | [herdcall/twiml.py](herdcall/twiml.py) |
| WebSocket protocol: `setup`, `prompt` (acts only on `last=true`), `interrupt` (keeps only `utteranceUntilInterrupt`, cancels the rest of the reply), `dtmf`, `info`, `error` | [herdcall/relay.py](herdcall/relay.py) |
| Strict outbound schema (`text` / `end` only, documented fields only: unknown fields would end the call with 64107) | relay.py, `tests/test_relay.py` |
| Session registry by `sessionId` and reconnect (`applicationReconnect`) restoring the draft and records | relay.py |
| Own silence timer (CR sends no prompt on silence): nudge, keypad offer, polite `end`, timed from the estimated end of HerdCall's own speech | relay.py, `tests/test_silence_timing.py` |
| `end` with `handoffData` → `/connect-action` → `<Dial>` + whisper `<Gather>` for the vet | app.py, `tests/test_app.py` |
| TTS normalisation: numbers as words, "Doctor" not "Dr.", "mils" not "ml" | [herdcall/speech.py](herdcall/speech.py) |
| `X-Twilio-Signature` validated on `/voice`, webhooks and the `/ws` upgrade; phone endpoints refuse all traffic without an auth token | app.py, `tests/test_signatures.py` |
| Per-turn latency (prompt received → first text token) recorded and shown live | dashboard "Live call" panel |

## Architecture

```mermaid
flowchart LR
  F[Farmer's phone] -- PSTN --> T[Twilio number]
  T -- "POST /voice" --> A[HerdCall FastAPI]
  A -- "TwiML Connect/ConversationRelay" --> T
  T <-- "WebSocket /ws (CR JSON: setup, prompt, interrupt, dtmf / text, end)" --> R[Relay session]
  B[Browser simulator] <-- "WebSocket /ws/sim (same CR JSON)" --> R
  R --> D[Dialogue: confirm, revisions, silence]
  D --> N[NLU: rules first]
  N -. "open-ended speech only" .-> L["LLM labeller (Groq gpt-oss-20b, Gemini fallback): tool calls, never prose, never withdrawal days"]
  D --> RU["Rules: HPRA SPC withdrawal table, S.I. 254/2023 calf clocks"]
  D --> DB[(SQLite: Art 108 records + revisions)]
  DB --> BUS[Event bus] -- SSE /api/events --> W[Live dashboard]
  DB --> P[Audit pack PDF]
  S[Scheduler 07:00 Europe/Dublin] -- "Twilio Calls API" --> T
  D -- "end + handoffData" --> V["/connect-action: Dial vet + whisper"]
```

**Design choice that matters for safety:** the LLM only labels what the farmer said (animal, product, quantity,
intent) through tool calls. It never writes the spoken reply and never sees or produces withdrawal numbers. Dates
come from deterministic code and the SPC table, so a model mistake can mislabel (and the read-back catches it before
saving) but cannot invent a withdrawal period. Closed questions ("yes", "press 1", "injection or spray?") are handled
by rules only, without a model call.

## Run it locally

Requirements: Python 3.12, Node 22.

```bash
git clone https://github.com/dataanalystram/herdcall && cd herdcall
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
(cd web && npm ci && npm run build)              # builds web/dist, served by the API
SCHEDULER=0 VALIDATE_TWILIO=0 uvicorn herdcall.app:app --port 8000
# open http://localhost:8000 and press "Ring HerdCall"
```

Without any keys it runs on the rules brain. Add `GROQ_API_KEY` (and optionally `GEMINI_API_KEY`) for the LLM
labeller. Docker: `docker build -t herdcall . && docker run -p 8000:8000 -e SCHEDULER=0 herdcall`.
Going live on a real Twilio number: [docs/DEPLOY.md](docs/DEPLOY.md).

## Tests

```bash
pytest -q                 # 412 backend tests: rules, NLU (adversarial), dialogue, CR protocol, signatures, PDF, LLM failure
ruff check . && bandit -q -r herdcall -lll
(cd web && npm test)      # 29 vitest
cd e2e && npm i && BASE_URL=https://herdcall.onrender.com npx playwright test   # against the deployed site
```

CI (GitHub Actions) runs backend, web, a Docker build that serves `/healthz` and the PDF, and gitleaks on every push.
Measured on the deployed site on 30 Dec 2026: Playwright e2e (aha call, keypad confirm, 7 am brief, live dashboard,
Los Angeles timezone), 11/11 passing; axe WCAG 2.2 AA with 0 violations on `/` and `/app` (desktop and mobile);
Lighthouse desktop 100 / 100 / 100 / 100 and mobile 99 / 100 / 100 / 100 (performance / accessibility / best
practices / SEO), CLS 0. Scores vary a few points between runs.

## Status and honest limitations

| Item | Status |
|---|---|
| Dialogue, rules, register, PDF, simulator, dashboard | Working on the deployed site, covered by tests |
| LLM labeller in production (Groq) | Live (`/api/preflight` shows `brain: hybrid`). Free-tier rate limits make it rest for 30 s and the rules answer instead |
| Gemini fallback | **UNVERIFIED**: the key returned 403 from our test environment |
| Real phone call over Twilio Conversation Relay | **UNVERIFIED until go-live**: the Twilio account must be upgraded (trial accounts can't use Conversation Relay). The protocol is exercised by our simulator and tests against the documented message schemas, not yet by Twilio itself |
| Voice (Polly Niamh en-IE) and Deepgram en-GB on Irish accents | **UNVERIFIED** until a real call |
| Phone latency end to end | **UNVERIFIED**. What we measure is server think time per turn in the simulator (rules: tens to a few hundred ms; with the LLM: roughly 0.35–1 s) |
| SMS receipts | Dry run until the line is live |
| Farmer validation | No farmer has used it yet; user research is from public sources (research/user-voices.md) |
| Coverage | Ireland only, 29 products. HerdCall does not file to AIM/ICBF and gives no dosing advice |

## Repository map

`herdcall/` backend · `web/` React + Vite + Tailwind front end · `tests/` pytest · `e2e/` Playwright, axe, Lighthouse ·
`research/` sourced facts, user voices, prior art · `docs/` [PRD](docs/PRD.md), [DESIGN](docs/DESIGN.md),
[DEPLOY](docs/DEPLOY.md), [SUBMISSION](docs/SUBMISSION.md), [COMPLIANCE](docs/COMPLIANCE.md), [SECURITY](docs/SECURITY.md).

Hero photo: Martin Abegglen, [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/), via
[Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Dairy_cows_on_pasture_in_Ireland.jpg), resized.
