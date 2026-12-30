# HerdCall security notes

- Twilio webhooks and the `/ws` socket check `X-Twilio-Signature` when `TWILIO_AUTH_TOKEN` is set (`VALIDATE_TWILIO=1`).
- The browser simulator (`/ws/sim`) is rate limited per IP and capped in concurrent sessions; it never accepts a
  brief script from the browser (the server builds it from the records).
- `/api/call-me` (judges' outbound trigger) only works when `TWILIO_LIVE=1`, validates E.164, and is rate limited
  per IP and per day. The number is not stored by HerdCall.
- No secrets in the repo (gitleaks in CI). Secrets live in Render environment variables only.
- CI gates: ruff, pytest, bandit (no High), pip-audit, web tests + build, Docker smoke test, gitleaks.

## Accepted advisory
| Advisory | Package | Why accepted | Review |
|---|---|---|---|
| GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940 (Medium, SIGFPE in `ImageMath` divide/modulo on crafted mode-I images) | Pillow ≤ 13.0.0 (no fixed release on PyPI as of 30 Dec 2026) | Pillow is pulled in only as a hard dependency of `fpdf2` (audit-pack PDF). HerdCall never imports `ImageMath`, never opens or accepts an image, and the PDF is text-only. | Remove the `--ignore-vuln` flag in `.github/workflows/ci.yml` as soon as Pillow ships a fix. |
