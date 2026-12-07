# Troubleshooting

Start with `macless doctor`: it checks every piece and prints the fix. Add `-v` to any command to see what's
happening underneath.

## No iPhone found over USB

- **Windows:** the Apple USB driver is missing. Install the free
  [Apple Devices](https://apps.microsoft.com/detail/9np83lwlpz9k) app from the Microsoft Store (or iTunes). You
  don't need to open it; its background service is what macless talks to.
- **Linux:** install and start `usbmuxd`.
- Use a cable that carries data (some charge-only cables don't), unlock the phone, and tap **Trust**.
- `macless devices` lists what's connected.

## Developer Mode

iOS 16 and newer refuse to open development apps until Developer Mode is on:

1. Install once (`macless install`). The switch only appears after that. `macless doctor --fix` can also reveal it.
2. On the iPhone: **Settings → Privacy & Security → Developer Mode → On**.
3. The phone restarts. Unlock it and tap **Turn On** to confirm.

## "Untrusted Developer"

That's for enterprise or free-account signing. Builds from macless use a regular development profile and
shouldn't show it. If they do, open **Settings → General → VPN & Device Management**, tap your developer
certificate, and trust it.

## App Store Connect said no (401)

The key ID, issuer ID or `.p8` file doesn't match, or the key was revoked. Run `macless setup` again. Also
check that your computer's clock is right: the API's tokens are time-limited.

## App Store Connect said no (403)

The key's role can't create certificates or profiles. Use a key with the **Developer** or **Admin** role, and
check that the Apple Developer Program membership is active and its agreements are accepted (App Store Connect
shows a banner when a new agreement is waiting).

## Too many certificates (409)

Apple limits development certificates per account. Revoke an unused one at
[developer.apple.com → Certificates](https://developer.apple.com/account/resources/certificates/list), or reuse an
existing one: `macless setup --p12 FILE --p12-password PASS`.

## The bundle ID is "not available"

Bundle IDs are unique across all of Apple: someone else already uses that one. Pick another
(`com.yourname.yourgame`) in the iOS export preset or in `macless.toml`.

## Install fails with a provisioning error

Remake the profile: `macless install --fresh-profile`. That's also the fix after you register a new iPhone or
renew the certificate.

## The game closes right after starting

- **The Godot versions differ.** The shell must come from the same Godot version as your editor; macless warns
  when they don't match. Each shell holds the engine of one exact version.
- **A GDExtension isn't included.** Plugins shipped as *static* libraries (`.a`) need a custom shell; see
  [custom-shell.md](custom-shell.md). `macless run -v` lists the frameworks it bundled.
- **Look at the log:** `macless logs`, then `macless launch` in another terminal. Crash reports:
  `python -m pymobiledevice3 crash ls`.

## Godot couldn't export the pack

- Open the project in the Godot editor once, so it imports the assets.
- iOS needs **ETC2/ASTC** textures: `macless init` turns that on, or *Project Settings → Rendering → Textures →
  VRAM Compression → Import ETC2 ASTC*.
- Check the iOS preset in *Project → Export* for red errors. `macless pack -v` shows Godot's full output.

## No prebuilt app shell for my Godot version

[Open an issue](https://github.com/cuneydi33/macless/issues/new?template=godot_version.yml) and it gets built.
Or build it yourself in a fork; see [custom-shell.md](custom-shell.md).

## Behind a proxy

go-ios talks to a local helper over HTTP, so macless removes `HTTP_PROXY`/`HTTPS_PROXY` for it. If downloads from
GitHub need the proxy, they still use it.

## Still stuck?

[Open an issue](https://github.com/cuneydi33/macless/issues/new?template=bug_report.yml) with the output of
`macless doctor` and the failing command run with `-v`. Remove anything private first: the log never contains
your `.p8` key or certificate password, but it does show your bundle ID and device name.
