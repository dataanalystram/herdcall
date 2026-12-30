# HerdCall — rules compliance matrix (Phase 0)

Source: Official Rules, https://twilio.devpost.com/rules (fetched and read 30 Dec 2026 12:40 GMT; Section 4 last updated 7 Dec 2026 10:50 ET).
Status values: DONE (evidence linked) · IN PROGRESS · TODO · NEEDS RAM · UNVERIFIED.
Re-checked at the end of every phase (log at bottom).

| # | Requirement (quoted/paraphrased from rules) | How HerdCall meets it | Evidence | Status |
|---|---|---|---|---|
| R1 | Submission period ends **Jan 25 2027 5:00 pm PT** (= Tue 26 Jan 01:00 Dublin) | Target submit Mon 25 Jan evening Dublin | — | TODO (calendar) |
| R2 | Judging Feb 4–16 2027 5 pm PT; project "available free of charge and without any restriction, for testing … until the Judging Period ends" | Render free web service + Twilio number funded through Feb 16; uptime monitor | — | NEEDS RAM (Twilio funding after promo expires Jan 25; see R9) |
| R3 | "build a real-time, interactive Voice AI agent using Twilio Conversation Relay or Twilio Agent Connect (recommended), or Media Streams or Elastic SIP Trunking" | Conversation Relay: `/voice` returns `<Connect><ConversationRelay>`; `/ws` implements the CR WebSocket protocol | herdcall/twiml.py, herdcall/relay.py, tests | IN PROGRESS (code done; live call UNVERIFIED until account upgraded) |
| R4 | Track 1: "interactive, voice-first AI agent or automated phone hotline. Connect your choice of AI orchestrator to a Twilio phone number" | Inbound hotline + outbound 7am brief; Groq/Gemini tool-calling NLU | — | IN PROGRESS |
| R5 | "must provide a phone number to dial the project OR provide a trigger for an outbound call … to a judge's provided phone number" | US Twilio number (to buy after upgrade) + optional "ring me" trigger with rate limit | — | NEEDS RAM (upgrade + buy number) |
| R6 | "Include the phone number you used in your Project" (submission form) | Put number in Devpost form + README + landing page | — | NEEDS RAM |
| R7 | Must "function as depicted in the video and/or expressed in the text description" | Video recorded against the deployed build; claims list in facts.md only | — | TODO |
| R8 | "newly created … or significantly modified after the start of the Submission Period" | Repo created 30 Dec 2026, all commits after Dec 1 | https://github.com/dataanalystram/herdcall commit history | DONE |
| R9 | Twilio account required; trial lacks Conversation Relay; one $25 promo per entrant, request form by **Jan 22 12:00 PT**; no fulfilment Dec 23–Jan 4; **promo expires Jan 25 5 pm PT**; used only to build the project | Ram requested the code (per brief); build/test now against the local CR protocol simulator; go live only with env vars | herdcall-progress.md | NEEDS RAM (receive code ≥ Jan 5, upgrade, apply via Billing > Add Funds > Promo Code). **Risk: anything after Jan 25 5pm PT is billed to Ram** — judging runs to Feb 16. Ram must decide whether to fund a few dollars or rely on the browser simulator + video. |
| R10 | Third-party SDK/API/data use must be authorised under their terms | Groq & Google AI Studio free tiers (API terms), HPRA SPC citations (links + short quotes, no PDFs redistributed), Fontshare/ITF free licence, GSAP standard licence, shadcn/MIT etc. Listed in NOTICE | NOTICE (TODO) | TODO |
| R11 | Public repo on GitHub/GitLab/Bitbucket with "all necessary source code, assets, and instructions required for the project to be functional" | README setup + .env.example + Render blueprint | — | TODO |
| R12 | "open source license file … detectable and visible at the top of the repository page (in the About section)" | MIT LICENSE at root (created with repo) | GitHub API `license` field to be checked after push (was null at creation; GitHub detects on next index) | IN PROGRESS |
| R13 | Text description explaining features | docs/SUBMISSION.md Devpost draft | — | TODO |
| R14 | Video **< 3 minutes**, shows project "functioning on the device for which it was built" (a phone), public on **YouTube**, no third-party trademarks / copyrighted music without permission | Script 2:50, live call in first 15 s, royalty-free or no music, avoid showing third-party brand labels (e.g. medicine packaging) unless OK | — | NEEDS RAM (filming on a farm, phone call footage) |
| R15 | [Optional] architecture diagram | Mermaid in README + PNG in Devpost | — | TODO |
| R16 | All materials in English | Yes | — | DONE |
| R17 | Original work, solely owned; open source allowed if we build on it | All code written for this project; deps listed with licences | — | IN PROGRESS |
| R18 | Not developed with financial/preferential support from Twilio/Devpost | $25 promo code is the published entrant credit, allowed by rules | — | DONE |
| R19 | Eligibility: age of majority; Ireland not excluded | Ram (Ireland) | — | DONE (Ram to confirm he is not a Twilio/Devpost employee/family) |
| R20 | Use of Twilio subject to Twilio ToS + AI addendum (Predictive and Generative AI/ML Features Addendum must be accepted for CR onboarding) | Onboarding step at go-live | https://www.twilio.com/docs/voice/twiml/connect/conversationrelay | NEEDS RAM |
| R21 | If site private, include login credentials | Dashboard is public demo data; no login | — | DONE (by design) |

## Judging criteria (equally weighted; tie-break order = listed order)
Stage One pass/fail: fits theme + "reasonably applies the required APIs". Stage Two:
1. **Technological Implementation** — CR use, real-time speech, interruptions, latency, non-trivial code, AI model integration. (Tie-break #1, so it matters most.)
2. **Design** — natural call, turn-taking, fitting voice, graceful errors.
3. **Potential Impact** — real problem, specific audience, demo shows delivery.
4. **Innovation/Idea** — beyond a support bot.
5. **Presentation** — video shows a live call end to end; what/who/how Twilio.

Note: rules say judging "may utilize … automated AI-driven analysis", so the README and Devpost text must state the CR features plainly (interrupt handling, DTMF, handoff, latency numbers) where a machine reader will find them.

## Re-check log
- Phase 0 (30 Dec 12:45): matrix created. Blocking items for go-live: R2, R5, R6, R9, R14, R20 all need Ram.
