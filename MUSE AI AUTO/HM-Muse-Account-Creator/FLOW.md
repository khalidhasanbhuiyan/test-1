# Local account workflow

## Setup

1. Select a Google OAuth Desktop client JSON created in your own project.
2. Add the Gmail accounts to the project's Test users list when required, and authorise each Gmail in Google's own consent screen. Gmail access is read-only and authorisations may expire.
3. Connect the Telegram account used with Fake Mail, import Proton OpenVPN configurations, and enter your OpenVPN credentials locally.
4. Enter each Gmail's account count. Optionally enter invite codes, their capacity and any known prior usage. Unknown prior usage remains unknown.

## Run

1. For each Gmail, choose a starting VPN config for that group. Signup starts with the app-managed VPN off. A successful fallback is preferred for later accounts in the same group; the next group starts with the following config. Disconnect any VPN started outside this app yourself. The VPN provider may assign a different IP even when a config is reused; changing config does not guarantee a different IP.
2. Generate a fresh target Fake Mail address and record the intended Gmail and target locally before opening the browser.
3. Sign up with the selected Gmail. Read a fresh signup OTP only from that authorised Gmail. If a waitlist appears, connect the selected VPN and reload; try other imported configs if it remains. Additional verification stops for review. The browser remains visible for user interaction.
4. When requested, attempt one invite code at a time. Count only an explicitly confirmed success. A clearly full code may be skipped; an uncertain result requires review instead of a blind retry.
5. Add and verify the target email using the Telegram inbox. Remove the original Gmail only after the target email is confirmed.
6. Close the browser session, save the outcome and continue only if the preceding steps are confirmed. Rotate to the next Gmail and VPN config after the configured count.

## Fail-safe rules

- Any CAPTCHA or security challenge is solved by the user in the existing browser; no automatic CAPTCHA solving is provided. If the page cannot be reliably reclassified, stop for review.
- Stop on unresolved waitlists, identity verification, account-creation refusal, unknown redemption results, mismatched emails, or incomplete removal. Do not continue creating accounts on uncertain state.
- The number displayed next to an invite code is based on verified local results and any authorised owner-panel observation. External use can make the number stale; unknown is never silently treated as zero.
- Gmail tokens belong in the OS credential manager. Do not log OTPs, passwords, Telegram sessions or raw OAuth credentials.
- No external dashboard or hosting is required. Google OAuth uses a short-lived loopback callback on the local machine.

## Verification

The upstream Playwright flow and the Telegram/VPN prototypes are not a verified complete integration. Live Google, Muse, Telegram and Windows tests are required before claiming that signup, redemption, email removal or logout works. Temporary Fake Mail accounts are unsuitable as the only recovery method for important accounts.
