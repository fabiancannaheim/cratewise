# Signing the app

Looked up 2026-12-26. Prices and rules change: check the linked pages before paying.

**Is it needed?** No. Everything builds and works unsigned. Without a signature Windows shows
"Windows protected your PC" and macOS "can't be opened" the first time.

**Never put a key or password into a chat, an issue or a file of this repository.** They go
straight into GitHub: repository → Settings → Secrets and variables → Actions.

## Windows

| Option | Cost | Open to a private person in Switzerland? |
|---|---|---|
| [SignPath Foundation](https://signpath.org/terms) | free | Yes, for open-source projects they accept. "SignPath Foundation" is shown as the publisher. Needs a signing policy in the README, two-factor login and an approval per release |
| [Certum Open Source](https://shop.certum.eu/code-signing.html) | from €69 for the certificate; price of the cloud version not confirmed | Yes. Your own name is shown ("Open Source Developer …") |
| [Azure Artifact Signing](https://azure.microsoft.com/en-us/products/artifact-signing) | about $10 a month according to a user post, not confirmed | Probably not: forum answers by Microsoft say private persons only in the USA and Canada |

**Recommendation:** apply at SignPath Foundation once 0.2.0 is public (they look at released
projects). A new certificate doesn't remove the Windows warning at once; it fades as more
people install the app.

## macOS

The [Apple Developer Program](https://developer.apple.com/programs/enroll/), 99 USD a year
(shown in local currency when you enrol), is open to private persons. Checking the app at
Apple ("notarization") costs nothing extra. There is no free way.

Steps when you want it: enrol; create a "Developer ID Application" certificate; then add the
secrets Tauri's build reads: `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`,
`APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD` (an app-specific password),
`APPLE_TEAM_ID`.

## Updates inside the app (needed before 0.2.0, free)

In-app updates use their own key pair, unrelated to the ones above. The app only installs
files signed with it. Once, in PowerShell, from the repository folder:

```powershell
cd ui
npx tauri signer generate -w "$HOME\.cratewise-update.key"
```

Choose a password. Then add in GitHub:

| Where | Name | Value |
|---|---|---|
| Secret | `TAURI_SIGNING_PRIVATE_KEY` | the content of `.cratewise-update.key` |
| Secret | `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | the password you chose |
| Variable (not secret) | `CRATEWISE_UPDATE_KEY` | the content of `.cratewise-update.key.pub` |

**Keep a copy of the key file and the password somewhere safe.** If they are lost, installed
copies can't update themselves any more and everybody has to download by hand once.
