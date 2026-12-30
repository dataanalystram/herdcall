# HerdCall — DESIGN.md (Phase 2)

## Idea: "the shed ledger"
The web side should feel like a well-kept farm record book that happens to be live: ruled lines, ink, a date
stamp, a tally — not a SaaS dashboard. The phone call is the product; the web shows proof that the call wrote
a correct record.

## Inspiration actually reviewed (30 Dec 2026)
| Source | What we looked at | What we take |
|---|---|---|
| GSAP showcase (gsap.com/showcase) — Holodomor hall, OTTO objects, Obys FORMAT | Motion used to reveal content in reading order, not decoration | One purposeful motion per event: a record row "inks in" (clip reveal left→right, 450 ms) when the call confirms it; waveform bars react to who is speaking |
| recent.design feed — "Voice AI input concepts", iOS live activities | Voice state shown as a compact live pill | A "line state" pill: Ringing → Listening → Thinking → Speaking, with ms timer |
| Fontshare (fontshare.com, ITF Free Font License) | Zodiak (serif, variable), Switzer (sans) | Zodiak for headlines/numbers on the ledger, Switzer for UI; tabular numerals for dates |
Not reviewed in this session (sites listed in the brief but not fetched): designeer.xyz, vibrant.design, stylemoth.com,
inspora.design, Codrops — marked UNVERIFIED; no claims made about them.

## Tokens
| Token | Value | Use | Contrast |
|---|---|---|---|
| paper | #F3EFE4 | page | — |
| paper-2 | #E9E3D3 | cards, ruled rows | — |
| ink | #1E2620 | body text | 13.5:1 on paper (12.1 on paper-2) |
| ink-2 | #4A5448 | secondary text | 6.9:1 on paper |
| grass | #2F5D34 | primary actions, "saved" | 6.7:1 on paper |
| hay | #8A5A12 | due-soon, warnings (text) | 5.2:1 on paper (4.6 on paper-2) |
| rust | #9C3B22 | withdrawal / stop | 6.0:1 on paper |
| line | #CFC6B0 | ruled lines, borders | decorative |
| night | #151A16 | simulator phone surface | paper text 15.3:1 |
Radius 6 px (paper corners, not pills). Shadows: none except the phone (1 soft drop). Spacing 4-pt scale.

## Type
Zodiak 500/700 (display 40–64 px, ledger numerals), Switzer 400/500/600 (UI 15–17 px, line-height 1.5).
Numbers: `font-variant-numeric: tabular-nums`.

## Icons
Lucide (MIT), 1.5 px stroke, 18–20 px. No emoji anywhere.

## Motion rules
- Only to explain state: call state change, record inked in, deadline countdown tick. ≤ 500 ms, ease "power2.out".
- `prefers-reduced-motion: reduce` → no motion, instant state.
- No parallax, no scroll-jacking, no looping decoration.

## Anti-slop list (checked in review)
No purple/blue gradients, no glassmorphism/blur cards, no emoji, no generic "hero + 3 feature cards", no stock
"AI brain" art, no fake logos/testimonials/user counts, no lorem ipsum, no dark-mode-by-default neon.

## Screens
1. **Landing** `/` — headline set like a ledger entry ("52 · Pen & Strep · 30 ml · milk out until Fri am"),
   the 15-second transcript playing in place, a "Try it in your browser" button to the simulator, the
   phone number (or "number goes live at judging" until Ram buys it), three facts with sources (F1, F3, F4),
   how it works (call → confirm → record → 7 am call) as a ruled timeline, not cards.
2. **Simulator + live dashboard** `/app` — left: phone (keypad, mic via Web Speech API when available, text box
   always); right: live ledger (records with revisions), transcript with interrupt marks, deadlines, latency strip.
3. **Register** `/app#register` — Art 108 table, printable.

## Accessibility
WCAG 2.2 AA: contrast above, focus rings 2 px grass, all controls keyboard reachable, live regions
(`aria-live=polite`) for transcript, `lang="en-IE"`, touch targets ≥ 44 px.
