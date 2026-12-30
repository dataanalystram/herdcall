# HerdCall: Devpost submission pack

Deadline: **25 Jan 2027, 5:00 pm PT = Tue 26 Jan 2027, 01:00 Dublin.** Submit on the evening of Mon 25 Jan (Dublin)
at the latest. Every claim below is either tested or sourced in [research/facts.md](../research/facts.md); lines marked
**[after go-live]** must be checked on a real call before submitting, or removed.

## Name and tagline

**HerdCall**: the farm register that rings you at seven.

## Elevator pitch (≤ 200 characters)

A phone line for Irish farmers: say what you gave which cow, it works out the withdrawal dates from the label,
writes the legal register on your yes, and rings you at 7 am with today's deadlines.

## Description (Devpost "About the project")

### Inspiration
In Ireland, 924 milk tests failed for antibiotic residues over 2022–2023, and the farmer pays for the milk thrown
away. 2.28 million calves were registered in 2025, and each one starts a legal clock: tag within 20 days,
register within 27. Every remedy given to a food-producing animal has to go in a register, with the withdrawal
period written down even when it is zero. In spring, dairy farmers work around 74 hours a week, and when something
happens they have wet gloves on or a calf in their arms. The record ends up on a cardboard box, or nowhere.

The voice tools that exist are smartphone apps. We wanted something that works from any phone with one call,
and that rings the farmer first when the law needs something from them.

### What it does
- **Ring it and say it.** "Fifty-two got twenty mils of Pen and Strep, no, thirty." HerdCall reads back thirty mils,
  the milk and meat withdrawal **end dates** from the HPRA label, and says to test the milk before it goes back in the
  tank. It never calls milk "safe".
- **Nothing is written until you say yes or press 1.** Corrections later become revision 2; revision 1 is kept.
- **Asks when it must, never guesses.** "A shot of Engemycin" is the injection (milk 96 h, meat 35 days), and a
  bare "Engemycin" gets "the injection or the spray?" A product it doesn't know is logged as "check label", with no
  invented withdrawal period.
- **Answers questions:** "Is 47 clear to sell?", "What's on withdrawal?", "What's due this week?"
- **Calls you at 7 am,** only when something is due: calf tag and registration deadlines and withdrawal end dates.
  Press 1 to repeat, 2 to snooze, or talk back.
- **Puts you through to the vet** with a whispered summary, so the vet knows the cow and the problem before saying hello.
- **Inspection pack PDF:** the register in the Art 108 layout, a withdrawal calendar, calf timeliness, the revision
  trail, what is left to complete, and a signature line.
- **Live dashboard and browser simulator,** so anyone can test the call without a phone.

### How we built it
- **Twilio Conversation Relay** carries the call. `/voice` returns `<Connect action><ConversationRelay>` with an
  Irish English neural voice (Amazon Polly Niamh), Deepgram nova-3 speech recognition, and hints built from the herd's
  own cow numbers and product names.
- Our **FastAPI WebSocket server** speaks the full protocol:
  - `setup` opens a session, stored by `sessionId` so a dropped socket resumes with the draft intact.
  - We act on `prompt` only when `last` is true.
  - On `interrupt`, we keep only `utteranceUntilInterrupt` and drop the rest of the reply.
  - `dtmf` works as a keypad confirm and for entering cow numbers.
  - Conversation Relay sends nothing during silence, so we run our own timer from the estimated end of our own speech.
  - Calls end with `end` and `handoffData` for the vet transfer. Every outbound message is checked against the
    documented schema.
  - Twilio signatures are validated on the webhooks and on the WebSocket upgrade.
- **AI with guard rails.** Rules handle closed questions (yes/no, keypad, "injection or spray?") instantly. Open
  speech goes to an LLM (Groq gpt-oss-20b, with a Gemini fallback) that may only call labelling tools: animal,
  product, quantity, intent. It never writes the reply and never sees a withdrawal number. Withdrawal dates come
  from deterministic code and a table of 29 cattle products, each read from section 3.12 of its official
  HPRA/EMA product sheet. If the model is rate limited, the rules take over mid-call.
- **Law in code:** calf deadlines from S.I. No. 254/2023 and EU 2021/520 (tag by birth + 20 days; register by the
  earlier of birth + 27 and tagging + 7). Register fields follow EU 2019/6 Art 108.
- **Web:** React, Vite and Tailwind, with a live dashboard over Server-Sent Events. The browser simulator sends the
  exact Conversation Relay JSON to the same dialogue code.
- **Quality:** 412 backend tests, including adversarial speech, every transcript from our internal judging rounds,
  protocol and signature tests, and PDF layout. 29 front-end tests. Playwright end-to-end runs against the deployed
  site, axe WCAG 2.2 AA shows 0 serious issues, and Lighthouse scores ≥ 90. CI runs ruff, bandit, pip-audit,
  gitleaks and a Docker smoke test.

### Challenges we ran into
- **Food safety beats fluency.** An early build mapped "a shot of Engemycin" to the spray, with zero withdrawal. We
  rebuilt the product model around brand and form, read every withdrawal from the SPC PDF, and made the assistant
  ask instead of guess.
- **Farmer speech.** "The brown one" is not cow number one. "Twenty, no, thirty" is a correction. "Mils" means ml.
- **Silence and turn-taking on a protocol that sends nothing during silence.**
- **Irish law had moved.** S.I. 77/2009 was revoked in 2023, so we work from the current S.I. 254/2023.

### Accomplishments that we're proud of
The 7 am call: an assistant that phones the farmer first, driven by legal deadlines, not marketing. And a register
an inspector can sign.

### What we learned
On a phone call, read-back and explicit confirmation are the interface. Every number spoken aloud has to come from
something you can cite.

### What's next
Trials with real farmers (none yet), more products, filing to the national calf registration system (AIM) where an
API allows it, and Irish-language prompts.

### Built with
twilio, conversation-relay, python, fastapi, websockets, sqlalchemy, sqlite, groq, gemini, react, vite, tailwindcss,
fpdf2, playwright, render, github-actions

## Links for the form
- Try it: https://herdcall.onrender.com (simulator) · https://herdcall.onrender.com/app (dashboard)
- Code: https://github.com/dataanalystram/herdcall (MIT)
- Video: YouTube link **[to record]**
- Phone number: **[after go-live]** `+1 …` (required field: "include the phone number you used")

## Testing instructions (paste into Devpost)

> No account needed. Open https://herdcall.onrender.com/app (the first load can take up to a minute if the free
> server was asleep). Press "Ring HerdCall" and type or say: "Fifty-two got twenty mils of Pen and Strep, no,
> thirty". Then say "yes" or press keypad 1. The record appears in the register within a second. Try "Is forty-seven
> clear to sell?", "Gave the brown one a shot of Engemycin", or silence. "Get this morning's 7 am call" plays the
> outbound brief. The "Protocol log" tab shows the raw Conversation Relay messages. Full guide:
> https://github.com/dataanalystram/herdcall/blob/main/JUDGES.md
> **[after go-live]** Phone: call +1 … , or enter passcode `……` and your number (+353/+44/+1) under "Have HerdCall
> ring your phone".

## Video script (target 2:50, hard limit < 3:00)

Rules: show the project working on a phone; a real call in the first 10 seconds; no copyrighted music; no
third-party brand packaging in shot (say product names, don't film boxes). Footage: screen capture, the phone call
(speakerphone plus captions), and CC or stock farm footage, credited at the end.

| Time | Picture | Sound |
|---|---|---|
| 0:00–0:10 | Phone on speaker on a gate post (stock shot), captions on. Cut to the dashboard as the row inks in. | **Real call:** "Fifty-two got twenty mils of Pen and Strep, no, thirty." → HerdCall's read-back starts. |
| 0:10–0:22 | Read-back captions; "yes"; dashboard row with milk and meat end dates. | HerdCall: "…That's the label date, so test her milk before it goes back in. Say yes or press 1 to save." Farmer: "Yes." "Saved." |
| 0:22–0:40 | Title card: **HerdCall: the farm register that rings you at seven.** Three sourced facts on screen. | VO: "924 failed antibiotic milk tests in two years. 2.28 million calves a year, each with a legal clock. And the record ends up on a cardboard box." |
| 0:40–1:05 | 07:00 clock animation → phone rings → the brief. | **Real outbound call:** "Morning Ram, HerdCall here with two jobs today…" Press 2, "snoozed". VO: "It calls you first, only when something's due." |
| 1:05–1:30 | Simulator: "a shot of Engemycin" → "which cow?" → injection read-back; unknown product → "I won't guess". | VO: "It asks instead of guessing, and every withdrawal date comes from the official label, not the AI." |
| 1:30–1:50 | Barge-in: talk over the read-back, the "cut off" mark; keypad 1; silence nudge. | VO: "Interrupt it, use the keypad, go quiet: it copes like a person would." |
| 1:50–2:10 | Architecture diagram; Protocol log tab scrolling; ms per turn. | VO: "Twilio Conversation Relay carries the call. Our server speaks the protocol: setup, prompt, interrupt, keypad, hand-off. The AI only labels what you said; code works out the dates." |
| 2:10–2:30 | Vet hand-off: "put me on to the vet" → second phone rings → whisper → press 1. | **Real call [after go-live].** |
| 2:30–2:45 | Inspection pack PDF: register, calendar, signature line. | VO: "And when the inspector comes, it's one PDF." |
| 2:45–2:50 | URL, GitHub, "Try it in your browser". Credits: photo CC BY-SA (Martin Abegglen), any stock footage. | VO: "HerdCall. Ring it with your hands full." |

Do not show or say: "safe", "files to AIM", time-saved figures, farmer testimonials (none exist), or latency
figures that weren't measured on the real line.

## Feedback answers (if Devpost asks about Twilio)
Draft after go-live, from the real experience: setup, voice choice, Deepgram on Irish accents, and the silence behaviour.

## Final go-live checklist (before submitting)
- [ ] Twilio upgraded, AI/ML addendum accepted, number bought, Voice URL set, Geo permissions IE/GB/US/CA (docs/DEPLOY.md §2)
- [ ] `/api/preflight`: `twilio_live: true`, `call_me: true`, `brain: hybrid`
- [ ] Real inbound call: 15-second script, barge-in, keypad 1, silence, unknown product, vet hand-off
- [ ] Real outbound: call-me normal and brief, to an IE and a US/UK number if possible
- [ ] README, JUDGES.md: number and passcode location filled in; UNVERIFIED rows updated
- [ ] `main` = the submitted build; CI green; Render deploys from `main`; `/healthz` ok
- [ ] keep-alive workflow on `main` (runs 4–16 Feb only)
- [ ] Video < 3:00, public on YouTube, real call in the first 10 s, credits
- [ ] docs/COMPLIANCE.md re-checked line by line
- [ ] Ram confirms he is not a Twilio/Devpost employee or family member
