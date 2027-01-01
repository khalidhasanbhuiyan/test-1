# Google Cloud Test User local test

This experimental Windows app tries to add one account to the Test users list of a Google Cloud project that you administer. It automates the visible Google Cloud Console UI, not a public test-user management API. It does not create projects, publish an OAuth app, change scopes, or grant Gmail access.

## Requirements

- Windows, Python 3.10+ with Tkinter, Node.js 20+, installed Google Chrome, and internet access.
- A Google Cloud project with Google Auth Platform configured as **External / Testing**.
- Your own Google account with permission to edit that project's test users.

## Use

1. Run `Start.bat` normally, not as Windows Administrator. The first run installs `playwright-core` from npm. No browser download is required; the tool uses an installed Chrome in a separate profile.
2. Enter your Google Cloud **project ID** (not display name) and the one Google account email you want to add. Click **Open Google Console**.
3. Sign in directly in the Chrome window as the project administrator. Complete any Google security checks yourself. If Google blocks the sign-in or asks for verification, the app cannot bypass it. Set the console language to English.
4. In Google's project selector, verify that the project ID matches the app. Wait until the **Google Auth Platform > Audience** page with **Testing** and **Test users** is visible.
5. Click **Add test user** in the local app. Confirm the project and email. The app attempts to add the address and verifies it in a list row after the dialog closes and the page reloads. If the result is **unconfirmed**, check the Google Cloud list manually before retrying.
6. Close the browser with the app. Adding a test user does not grant Gmail access: the owner of that Gmail must still sign in and consent through Google separately.

## Privacy and limits

The app does not ask for your Google password or login code. Chrome stores the dedicated browser profile under `%LOCALAPPDATA%\GoogleCloudTestUser\browser-profile`; it may contain a powerful signed-in administrator session. The project ID is saved alongside it for convenience. Do not share these files, and protect your Windows account. You can sign out in that Chrome window when finished. The app opens no public server.

The project ID in the URL is checked, but you must also confirm the project in Google's selector before each change. Google can change its interface, block automated browsers, require further verification, or limit the number of test users. The code stops if its expected controls are ambiguous and does not claim success without seeing the email in a list row. Some page layouts may prevent verification even after Google saved the change.

This prototype has mocked tests and a local sample-page browser test. It has not been verified with a real Google Cloud project, and is separate from the Muse account creator. Never send passwords, verification codes, browser profile files, or OAuth tokens in chat.
