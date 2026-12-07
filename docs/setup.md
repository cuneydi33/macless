# Setting up your Apple developer account

macless needs one thing from Apple: an **App Store Connect API key**. With it, macless makes your development
certificate, registers your iPhone and creates provisioning profiles, all from your PC. You do this once per
computer.

You need a membership in the [Apple Developer Program](https://developer.apple.com/programs/) ($99/year). With
only a free Apple ID, skip this page and use [`macless ipa` with Sideloadly](#free-apple-id) instead.

## 1. Create the API key

1. Open **[App Store Connect → Users and Access → Integrations → App Store Connect API](https://appstoreconnect.apple.com/access/integrations/api)**.
   (If it's your first key, Apple asks you to *Request Access*. That's instant for the account holder.)
2. Under **Team Keys**, click **+** (Generate API Key).
3. Name it `macless` and pick the **Developer** role (Admin works too).
4. Click **Generate**.

On the keys page, note two values:

- the **Issuer ID**, shown above the list of keys (a UUID like `69a6de7e-...`);
- the **Key ID** of the new key (10 characters, like `2X9R4HXF34`).

Then click **Download** next to the key. You get `AuthKey_<KEY ID>.p8`. **Apple lets you download it only once**,
so keep it somewhere safe. macless also keeps a copy in `~/.macless`.

> The `.p8` file is a secret: anyone who has it can manage your apps and certificates. Don't commit it to git
> and don't share it. The Key ID and Issuer ID are not secrets.

## 2. Run setup

```powershell
macless setup
```

It looks for the newest `AuthKey_*.p8` in `~/.appstoreconnect`, Downloads and Desktop. Press Enter to accept, or type another
path. Then it asks for the Key ID (also guessed from the file name) and the Issuer ID.

Without questions, for scripts:

```powershell
macless setup --key-file C:\keys\AuthKey_2X9R4HXF34.p8 --key-id 2X9R4HXF34 --issuer-id 69a6de7e-0000-0000-0000-000000000000
```

macless then:

1. checks the key with Apple;
2. makes a **development certificate**: the private key is generated on your PC and never leaves it, and Apple
   signs the certificate;
3. registers your iPhone if it's plugged in (otherwise on the first `macless run`).

### Already have a development certificate?

Apple allows only a few development certificates per account. To reuse one you already have (exported from a
Mac's Keychain as a `.p12`, or made by another tool):

```powershell
macless setup --p12 my-dev-cert.p12 --p12-password "..."
```

Make a fresh one any time with `macless setup --new-cert`.

## 3. Prepare the iPhone

- **Windows:** install Apple's USB driver. It comes with the free
  [Apple Devices](https://apps.microsoft.com/detail/9np83lwlpz9k) app from the Microsoft Store (or with iTunes).
  You don't need to open it. **Linux:** install `usbmuxd`.
- Plug the iPhone in with a cable, unlock it, and tap **Trust** when it asks about this computer.
- Turn on **Developer Mode**: *Settings → Privacy & Security → Developer Mode*. The switch only shows up once a
  development app has been installed, so do your first `macless run`, then turn it on, restart, and confirm.
  `macless doctor --fix` can also make the switch appear.

Check everything with:

```powershell
macless doctor
```

## Free Apple ID

Without the paid program you can't use the API, but you can still get a build onto your phone:

```powershell
macless ipa
```

This makes `YourGame.ipa`, unsigned. Open it with [Sideloadly](https://sideloadly.io) (Windows/macOS) or
[AltStore](https://altstore.io), sign in with your Apple ID, and it installs. Apps signed with a free account
expire after 7 days, and Apple limits you to 3 such apps at a time.
