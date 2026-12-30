# Deploying HerdCall

The demo runs on one **free** Render web service (Docker, Frankfurt): https://herdcall.onrender.com.
Nothing here needs a paid resource except the Twilio phone line itself (see "Cost" at the end).

## 1. Render

- Blueprint: [render.yaml](../render.yaml) (free plan, Docker, health check `/healthz`, deploys from `main`).
- Or by hand: New → Web Service → this repo → Runtime Docker → Instance type Free → Health check path `/healthz`.
- SQLite lives on the container's disk. On the free plan that disk is wiped on every deploy or restart, and the demo
  herds are re-seeded at start-up. That is fine for a demo; a real deployment would use Postgres via `DATABASE_URL`.

### Environment variables

| Variable | Default | What it does |
|---|---|---|
| `PUBLIC_HOST` | request Host header | Public host name, e.g. `herdcall.onrender.com`. Used to build the `wss://…/ws` URL in TwiML and to check Twilio signatures. **Set it in production.** |
| `TWILIO_ACCOUNT_SID` | — | Twilio account (secret). |
| `TWILIO_AUTH_TOKEN` | — | Validates `X-Twilio-Signature` on `/voice`, webhooks and the `/ws` upgrade, and places calls (secret). Without it the phone endpoints refuse all traffic. |
| `TWILIO_FROM_NUMBER` | — | The Twilio number in E.164, used for outbound calls and SMS. |
| `PUBLIC_PHONE_NUMBER` | — | The number shown on the site and in `/api/preflight`. |
| `TWILIO_LIVE` | `0` | `1` lets HerdCall place real calls (7 am brief, call-me) and send real SMS. Needs the three Twilio values. |
| `VALIDATE_TWILIO` | `1` | `0` turns signature checks off **and** forces live mode off. Local development only. |
| `JUDGE_PASSCODE` | — | Required for `/api/call-me` to ring anyone. Without it call-me stays off even when live (toll-fraud guard). |
| `CALL_ME_PER_HOUR` / `CALL_ME_PER_DAY` / `CALL_ME_PER_NUMBER_DAY` | 3 / 25 / 3 | Call-me limits per visitor IP, in total, and per number (the number is kept only as a hash). |
| `GROQ_API_KEY` | — | LLM labeller (Groq, `GROQ_MODEL` default `openai/gpt-oss-20b`). |
| `GEMINI_API_KEY` | — | Fallback labeller (`GEMINI_MODEL` default `gemini-2.5-flash-lite`). |
| `BRAIN` | `hybrid` | `hybrid` (rules first, model for open speech), `rules` (no model). |
| `SCHEDULER` | `1` | The 7 am Europe/Dublin brief scheduler. |
| `DEMO_PER_VISITOR` / `DEMO_MAX_HERDS` / `DEMO_IDLE_HOURS` | 1 / 150 / 24 | Each browser gets its own copy of the demo herd; old idle copies are dropped. |
| `SIM_SESSIONS_PER_HOUR` / `SIM_MAX_CONCURRENT` | 30 / 20 | Browser-simulator limits. |
| `SILENCE_GAPS_S` | `6,6,8` | Silence nudge, keypad offer, goodbye (seconds after HerdCall stops speaking). |
| `RECONNECT_GRACE_S` | `10` | How long a dropped Conversation Relay socket can resume by `sessionId`. |
| `CR_TTS_PROVIDER` / `CR_VOICE` / `CR_TTS_LANGUAGE` | `Amazon` / `Niamh-Neural` / `en-IE` | Conversation Relay voice. If Twilio rejects the pair (error 64101), set `CR_TTS_PROVIDER=ElevenLabs` and `CR_VOICE=` (empty) to use the default voice. |
| `CR_STT_PROVIDER` / `CR_SPEECH_MODEL` / `CR_STT_LANGUAGE` / `CR_LANGUAGE` | `Deepgram` / `nova-3-general` / `en-GB` / `en-GB` | Speech recognition. |
| `DATABASE_URL` | `sqlite:///./herdcall.db` | Any SQLAlchemy URL. |

Never commit values. Put secrets in Render → Environment only.

## 2. Twilio (go-live checklist)

Trial accounts cannot use Conversation Relay, so these steps wait until the account is upgraded.

1. **Upgrade the account** and apply the hackathon promo code (Billing → Add funds → Promo code). The code
   expires 25 Jan 2027 5 pm PT; anything after that is billed to the card on file.
2. **Accept the Predictive and Generative AI/ML Features Addendum** (Console → Voice → Settings → General). Conversation
   Relay won't start without it.
3. **Buy a US voice number** (SMS-capable if you want receipts).
4. On the number, **A call comes in → Webhook → `https://herdcall.onrender.com/voice` (HTTP POST)**.
   HerdCall answers with `<Connect action="/connect-action"><ConversationRelay url="wss://herdcall.onrender.com/ws" …>`.
5. **Geo permissions** (Console → Voice → Settings → Geo permissions): enable outbound calls to **Ireland, United
   Kingdom, United States and Canada** only. These are the only countries `/api/call-me` accepts, and leaving the
   rest off limits toll fraud.
6. Set on Render: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `PUBLIC_PHONE_NUMBER`,
   `PUBLIC_HOST=herdcall.onrender.com`, `JUDGE_PASSCODE`, then `TWILIO_LIVE=1`. Redeploy.
7. Check `https://herdcall.onrender.com/api/preflight`: `twilio_live: true`, `call_me: true`, the phone number shown.
8. **Make a real call** and say the 15-second script. Check: the greeting voice, barge-in, keypad 1, the record on
   `/app`, the SMS. If the voice is rejected (64101), use the fallback in the table above.
9. Trigger call-me to your own phone (normal line and 7 am brief), then the vet hand-off with a second phone as "the vet".
10. Update README and JUDGES.md with the number and the passcode location, and mark the UNVERIFIED rows that are now proven.

## 3. Keeping it awake during judging only

A free Render service sleeps after 15 minutes without traffic and takes about 50 seconds to wake, which would break
a judge's phone call. [.github/workflows/keepalive.yml](../.github/workflows/keepalive.yml) pings `/healthz` every
10 minutes **only from 4 to 16 Feb 2027** (judging ends 16 Feb 5 pm PT): its cron fires only on 4–17 February and
the step skips outside 4 Feb 00:00 UTC – 17 Feb 02:00 UTC. That is about 314 hours, inside Render's 750 free hours
a month. The rest of the time the service sleeps. Scheduled workflows run from the default branch, so this needs the
file on `main`. To test it, run the workflow by hand (Actions → keep-alive → Run workflow): outside the window it
logs "outside judging window" and exits.

## 4. Cost

- Render: free plan only. Groq and Gemini: free tiers (rate limited; HerdCall falls back to rules).
- Twilio: the phone number and per-minute Conversation Relay, voice and SMS charges. The hackathon promo covers the
  build period; whether to keep the line funded from 25 Jan to 16 Feb is the owner's decision. If it is not funded,
  the browser simulator, which runs the same code and protocol, remains the way to test.
