# HerdCall — PRD (Phase 2)

## One user, one job
**Mary, 52, runs a 110-cow spring-calving dairy herd in Co. Limerick.** In February she works ~74 h a week (F4).
Her hands are wet, gloved or holding a calf when things happen. The law wants a written record of every remedy
(EU 2019/6 Art 108, L4) and a tag on every calf within 20 days (L2). Today she writes it on a cardboard box,
the back of her hand, or not at all — and one forgotten withdrawal can put antibiotic milk in the tank
(924 failed antibiotic tests in 2022–23, F1; the farmer pays for the whole tanker load).

**Job:** "When something happens to an animal, let me say it once, out loud, and know it's written down right —
with the dates worked out for me."

## The 15-second aha (first thing in the video and on the landing page)
Mary rings, says *"Fifty-two got twenty mils of Pen and Strep, no — thirty."* HerdCall answers in about a second:
*"Thirty mils Pen and Strep for fifty-two. Her milk stays out of the tank until Friday morning — that's the label
date, test her before she goes back in. Say yes or press 1 to save."* She says "yeah". The dashboard row appears live,
the SMS receipt lands.

## Scope (v1)
1. Inbound call: log a calving or a treatment by voice; corrections mid-sentence and after read-back; explicit
   confirm before save (spoken "yes" or keypad 1; 2 = change); revisions kept (never overwrite).
2. Ask: "Is 47 clear to sell?", "What's on withdrawal?", "What's due this week?".
3. Vet hand-off: "put me on to the vet" → HerdCall ends the relay with handoffData; Twilio dials the vet; the vet hears
   a whisper summary and presses 1 to accept (otherwise the farmer hears "the vet didn't pick up; I texted them").
4. Silence: nudge at 6 s ("Still there? Take your time."), offer keypad at 12 s, end politely at 20 s with records saved.
5. 7 am outbound brief call with today's legal deadlines (tag/register clocks, withdrawal end dates); press 1 repeat, 2 snooze.
6. SMS receipt after each call (dry-run until Twilio is live).
7. Web: landing page, live dashboard (calls, transcript, records, register, deadlines, latency), and an in-browser
   simulator that speaks the exact Conversation Relay JSON protocol to the same `/ws` endpoint.

## Non-goals
Filing to AIM/ICBF (we never claim to file); dosing advice; diagnosing; any medicine not in the verified table
(HerdCall says it won't guess a withdrawal); payments; multi-herd accounts and login (demo herd only).

## Success metrics (measured, not claimed)
- Voice turn latency (prompt received → first text token sent) p50 < 300 ms with rules brain, < 1200 ms with LLM; shown live.
- 100% of saved treatments have every Art 108 field that can be captured by voice; supplier/evidence flagged "to complete".
- Adversarial NLU suite passes (numbers, corrections, noise, silence, DTMF).
- Lighthouse ≥ 90 (perf, a11y, best practices) on the deployed landing; axe: 0 serious/critical.

## Acceptance criteria (testable; each maps to a test id in tests/)
### Voice / protocol
- AC1 `setup` → the app creates a session keyed by `sessionId`; a second socket with the same `sessionId` and `reconnectAttempt` ≥ 1 resumes the same dialogue (draft and records preserved). [test_relay::test_reconnect_resumes]
- AC2 Every outbound message validates against the documented schema: `text` only has {type, token, last, lang, interruptible, preemptible}; `end` only {type, handoffData}; nothing else is sent. [test_relay::test_outbound_schema]
- AC3 `prompt` with `last=false` never triggers a reply; `last=true` does. [test_relay]
- AC4 `interrupt` cancels remaining tokens of the current reply and records `utteranceUntilInterrupt`. [test_relay::test_interrupt]
- AC5 Silence: 6 s → nudge; 12 s → keypad offer; 20 s → `end` after saving nothing unconfirmed. Timer resets on prompt/dtmf. [test_relay::test_silence]
- AC6 Calls are ended only with an `end` message, never by closing the socket. [test_relay]
- AC7 Spoken text never contains "Dr." (spelled "Doctor"), digits for animal numbers or "ml" — numbers are words. [test_dialogue::test_tts_normalised]
### Records
- AC8 Nothing is saved before an explicit yes / DTMF 1; "no"/2 asks what to change. [test_dialogue::test_confirm_before_save]
- AC9 A correction after save creates revision n+1 and voids revision n (both kept, linked). [test_dialogue::test_revision]
- AC10 Treatment record has: first administration date, product, licence, quantity, animal, administered by, prescribing vet, withdrawal END date for meat and (if applicable) milk, withdrawal stated even if zero, duration of treatment; supplier + evidence fields present (nullable, flagged). [test_rules, test_dialogue]
- AC11 Milk is never called "safe"/"clear"; read-back says "label date" and "test". [test_dialogue::test_milk_wording]
- AC12 Calf: tag_by = dob+20; register_by = min(dob+27, tagged_on+7). [test_rules]
### Hand-off
- AC13 "Put me on to the vet" → `end` with handoffData {reason, summary, to}; `/handoff` (Connect action) returns `<Dial action><Number url=/whisper>`; `/whisper` returns `<Gather numDigits=1>` reading the summary; digit 1 → bridge, else hang up the vet leg. [test_app::test_handoff_flow]
### Web
- AC14 `/healthz` returns 200 JSON {ok, db, version, brain}. [test_app]
- AC15 Simulator page completes the aha script end to end against the deployed URL. [e2e/aha.spec]
- AC16 Dashboard shows the new record within 1 s of confirmation (SSE). [e2e]
