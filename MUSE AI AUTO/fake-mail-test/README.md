# Muse Local Workflow: Experimental Beta

This is a local Windows prototype, not a verified production account creator. It combines the previously tested Telegram/Fake Mail and Proton OpenVPN components with Gmail OAuth, optional invite-code redemption, and a sequential batch scheduler. It has not been tested end to end against current Google and Muse services.

## Setup

1. Install Python 3.10+ with Tkinter, Node.js 20+, and OpenVPN Community for Windows. Use only Proton `.ovpn` files downloaded from your own account.
2. Create your own Google Cloud project, enable Gmail API, set up a Desktop OAuth client, and download its JSON. When the app is External / Testing, add each Gmail to Test users in Google Cloud. The separately bundled `google-cloud-test-user` prototype can attempt this with your admin login; it is not automatically integrated into the main app or verified against a live Google project.
3. Run `Start-Account-Test.bat` as Administrator. The first run installs Python and Node dependencies and Playwright Chromium. OpenVPN may need Administrator rights; do not run untrusted `.ovpn` files.
4. Import your Proton `.ovpn` files or folder. Use **Choose VPN** to search by filename and scroll through the complete matching list using the touchpad, mouse wheel or scrollbar. In **Gmail signup accounts**, select the Desktop OAuth JSON. Paste multiple Gmail addresses on separate lines or separated by commas, or use **Import .txt**. Set **Accounts each** before choosing **Add / update all**; it applies to every pasted Gmail. Select multiple rows with Ctrl+click or Shift+click, or use **Select all**. Change their counts together with **Accounts each** and **Apply count to selected**. To change just one entry, select it and use **Edit selected**. Use **Connect selected** or **Connect all Gmails**; Google still requires you to grant consent for each account. Gmail read-only access permits reading the entire inbox, not just OTPs. Tokens are stored in Windows Credential Manager.
5. Connect your Telegram account and start `@fakemailbot` in Telegram. Never share your Telegram login code or session file. The session is stored in `%LOCALAPPDATA%\FakeMailLocalTest`.
6. Optionally paste six-character invite codes separated by spaces or commas and enable redemption. A default capacity of 3 is used. Local successes are counted; remaining use is shown as unknown unless it can be verified or the code reports full. To read a code owner's panel, open the separate owner browser, sign in yourself and open the Invite friends panel, then click **Read invite panel**. Close that browser before starting a batch.
7. For the first live experiment use **one Gmail and count 1**. The default **Run selected Gmails only** mode uses only highlighted rows; untick it explicitly to run all listed Gmails. The confirmation states the number of Gmails and account attempts. The app checks each selected Gmail against the live Gmail profile before starting, which requires internet. Do not keep the separate VPN connection-test tunnel running. Click **Start account flow**, review the real-account warning, and enter the Proton OpenVPN username and password locally.

## What the flow attempts

The app generates a fresh target Fake Mail address, signs up using the selected Gmail with the **app-managed VPN off**, and reads a fresh Gmail OTP. If Muse shows a waitlist, it tries the selected Proton configuration, reloads, and may try other imported configurations if the waitlist remains. A successful fallback becomes the preferred configuration for subsequent accounts in the same Gmail group; the next group starts at the following configuration. It then optionally redeems one code, verifies the new email using Telegram, removes the old Gmail and closes the temporary browser session. It continues only after the preceding attempt reports a verified `created` result. Disconnect any VPN started outside this app yourself: the app does not control it. The VPN disconnects after each account. Reusing a configuration does not guarantee the same IP, and changing one does not guarantee a different public IP.

Known CAPTCHA widgets are shown in the existing browser for you to solve. The app attempts to resume when the widget disappears; otherwise click **Resume after CAPTCHA**. Additional verification, profile details, existing-account screens, an unresolved waitlist, or unclear outcomes stop for review. CAPTCHA solving and bypassing verification are never automated.

Invite-code use is recorded locally only after a recognised success. A recognised full-code response switches to the next code. The app records a pending attempt before submission; an uncertain outcome or interruption blocks further redemption until you review it manually. Codes used outside this app can have stale counts. Never assume the displayed number is an authoritative live balance.

## Important limitations

- If a file-selection dialog is open, close or complete it before scrolling the app. Use two-finger touchpad scrolling or the scrollbar and **Up/Down** page buttons on the right. Lists with more rows can scroll independently. Windows touchpad driver behaviour still needs live verification.
- **Stop current operation** in the Gmail section stops an active Gmail connection sequence or requests that the account flow stop. When stopping Gmail consent, the external Google browser may stay open. Already granted Google permissions are not revoked; check the list before continuing.
- A real account can be created even if a later step fails. Inspect `%LOCALAPPDATA%\FakeMailLocalTest\account-test-history.jsonl` and the account before retrying. There is no automatic resume after an uncertain or partial run.
- Fake Mail is a third-party, temporary inbox. Losing it may prevent account recovery; do not use it as the only recovery address for important accounts.
- The app verifies Gmail removal conservatively and closes its browser context, but this does not prove remote sessions were revoked. Public IP and DNS routing are not independently verified; this manual VPN connection does not include the Proton app's kill switch.
- OTP matching is intentionally strict. A different sender, HTML-only message, unknown page layout, or a Telegram timestamp rounded to the same second can cause a timeout rather than risk using the wrong code.
- Gmail, Telegram and owner-browser sessions are sensitive. OTPs and passwords must never be shared. The Proton OpenVPN password is passed to a local worker and a temporary plaintext file, normally deleted on disconnect; a crash can leave it in the Windows temp folder. The owner browser profile can retain its login.
- Muse, Google, Telegram or Proton can change their interfaces, eligibility rules and access restrictions. The local tests do not prove live interoperability, successful signups, or successful redemptions.

## Tests

Run `py -3 -m unittest` from this folder after installing requirements. Node tests in `HM-Muse-Account-Creator/test` use mocks; optional browser tests use a local synthetic page.
