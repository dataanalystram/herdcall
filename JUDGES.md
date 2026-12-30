# Testing HerdCall (for judges)

Everything below is free and needs no account. Your browser gets its own copy of a demo herd
("Ballyhoura View Farm"), so nothing you do affects other judges. The site is on a free host: if the first page
load takes up to a minute, the server was asleep; after that it is fast.

## 1. In the browser (3 minutes, works today)

Open **https://herdcall.onrender.com/app** (the live dashboard with the phone simulator). The simulator speaks the
exact Conversation Relay JSON messages (`setup`, `prompt`, `dtmf`, `interrupt` in; `text`, `end` out) to the same
dialogue code as the phone line. Type in the box, or press the microphone button in Chrome to speak.

1. Press **Ring HerdCall**. It answers and says it is an AI.
2. Say or type: `Fifty-two got twenty mils of Pen and Strep, no, thirty`
   - It reads back **thirty** mils (the correction), the milk and meat **label dates**, and asks you to confirm.
   - Nothing is in the register yet.
3. Say `yes`, or open **Keypad** and press **1**. "Saved." The row inks into the register on the right within a second.
4. Try the hard cases:
   - `Gave the brown one a shot of Engemycin` → it asks which cow (it won't take "one" as a cow number); then
     `Forty-one`, `Ten mils` → the Engemycin **injection** read-back ("a shot" means the injection, whose withdrawal
     differs from the spray). A bare `Forty-one got ten mils of Engemycin` gets "the injection or the spray?"
   - `Is forty-seven clear to sell?` or `What's on withdrawal?` → answers from the register.
   - `Change the last one to twenty mils` after saving → read-back, `yes` → "Saved as revision two"; revision 1
     stays in the history.
   - `Forty-four got ten mils of Zorbaflex` (not a real product) → it won't guess a withdrawal; say `save it`, it
     reads it back as "check label", say `yes`. The register and the withdrawal calendar show "check label" (no
     invented date), and the dashboard keeps working after a reload.
   - `Put a tube of Cobactan into forty-eight, sorry, forty-nine` → "Forty-nine, one tube of Cobactan…" (tubes are
     counted, never mils); then `no it was fifty` → the cow changes to fifty, the dose stays one tube.
   - `How long is Ketofen?` → the label withdrawal straight from the table, no animal needed.
   - Stay silent → roughly 6 to 11 seconds after HerdCall stops talking (it estimates when its own speech ends): "Still there? Take your time.", then the keypad
     offer, then a polite goodbye (nothing unconfirmed is saved). The timer counts from the estimated end of its own
     speech, so after a long read-back it waits longer.
   - `Put me on to the vet` → the hand-off (on the phone line Twilio dials the vet with a whisper summary).
5. Press **Get this morning's 7 am call** for the outbound brief built from the herd's deadlines. Press 1 to repeat,
   2 to snooze, or say "snooze it".
6. Open the **Protocol log** tab to see the raw messages, each turn's server time in ms, and which turns went to the
   model and which were answered by rules.
7. Open **https://herdcall.onrender.com/api/audit-pack.pdf**: the inspection pack with your new record in it.
8. **Reset my demo herd** puts everything back.

## 2. On a real phone

> Status on 30 Dec 2026: **not live yet.** Twilio trial accounts cannot use Conversation Relay; the line goes live
> once the account is upgraded (see docs/DEPLOY.md). Until then, `/api/preflight` reports `"twilio_live": false`
> and the call-me box says the line is not live. This section will be filled in with the real number and passcode
> before submission.

- **Ring it:** `+1 XXX XXX XXXX` (US number). Try the same lines as above.
- **Have it ring you:** on https://herdcall.onrender.com, in **Have HerdCall ring your phone**, enter the passcode
  `JUDGE PASSCODE IN THE DEVPOST TESTING INSTRUCTIONS` and your number in international format
  (+353 Ireland, +44 UK, +1 US/Canada). Choose the normal line or the 7 am brief.
  - Limits that protect against toll fraud: a passcode, 3 calls per number per day, 3 per hour per visitor, 25 a day in total.
  - We never store your number; only a one-way hash is kept for the daily limit.

## What to look for

| Criterion | Where to see it |
|---|---|
| Conversation Relay use | Protocol log tab; [herdcall/relay.py](herdcall/relay.py), [herdcall/twiml.py](herdcall/twiml.py); README "How Conversation Relay is used" |
| Interruptions | Send a new line while HerdCall is still "speaking": the reply is cut and marked "cut off", and only the heard part counts |
| Latency | "ms to first word" on the phone and per turn in the log (server think time; phone audio adds Twilio's STT/TTS time) |
| AI model integration | `/api/preflight` shows `brain: hybrid` (Groq gpt-oss-20b labeller, rules fallback). The model labels speech; withdrawal dates are always computed from the HPRA label table |
| Graceful errors | Unknown products, unclear cow numbers, silence, model rate limits (the rules take over), keypad fallback |
