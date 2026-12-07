# How macless works

## Two halves of an iOS game

A Godot game on iOS is an `.app` bundle with, mainly:

| File | What it is | Who can make it |
|---|---|---|
| `YourGame` | The engine, compiled for iOS (arm64) | Xcode only, so a Mac |
| `YourGame.pck` | Your game: scripts, scenes, imported assets | Godot on **any** OS (`--export-pack`) |
| `Info.plist` | Name, bundle ID, orientations, icons ... | Anything that writes plists |
| `Launch Screen.storyboardc` | The screen iOS shows while the app starts | Xcode, or patched in place |
| `embedded.mobileprovision` + `_CodeSignature` | Proof that Apple lets this app run on this phone | Any code signer with a certificate and a profile |

The engine binary is the only part that needs a Mac, and it's the same for every game made with the same Godot
version. macless therefore compiles it **once per Godot version**, in public CI, and reuses it for everyone.

## The app shell

[`.github/workflows/shell.yml`](../.github/workflows/shell.yml) does this, for a Godot version you give it:

1. On Linux, it downloads that Godot version and its official export templates, and exports the tiny project in
   [`shell/project`](../shell/project) as an Xcode project.
2. On a macOS runner, it archives that project with Xcode, **unsigned** (`CODE_SIGNING_ALLOWED=NO`).
3. It zips the `.app` without its `.pck` and publishes it as the release `shell-<version>`, with a SHA-256
   checksum and a `shell.json` that records the Godot and Xcode versions.

The shell project has no content and no boot splash image. Its launch screen colour is a placeholder that macless
replaces with each game's own colour.

## What `macless run` does

1. **Finds the project** (the nearest `project.godot`), its iOS export preset and `macless.toml`.
2. **Finds the iPhone** over USB (pymobiledevice3 → Apple's usbmuxd driver).
3. **Signing assets**, through the App Store Connect API (JWT-authenticated REST, ES256):
   - the development certificate made by `macless setup` (an RSA key generated locally, a CSR, Apple's
     signature);
   - the iPhone's registration (`/v1/devices`);
   - the bundle ID (`/v1/bundleIds`), registered on first use;
   - an `IOS_APP_DEVELOPMENT` profile for that bundle ID, covering your registered devices. It's cached in
     `~/.macless/profiles` and remade when it's close to expiring, misses this phone, or was made for another
     certificate.
4. **Downloads the shell** for the editor's Godot version, once, after checking its checksum.
5. **Exports the pack**: `godot --headless --path <project> --export-pack <iOS preset> Game.pck`. This needs no
   export templates.
6. **Draws the icon** at every iOS size with Godot itself (PNG or SVG), on the game's background colour.
7. **Assembles the app**: copies the shell, renames the binary after the game, puts the pack in, sets
   `Info.plist` (name, bundle ID, version, orientation, icon files, file sharing), repaints the launch screen,
   and copies GDExtension iOS frameworks into `Frameworks/`.
8. **Signs and installs** with go-ios (`ios sign app --install`): it writes the profile, signs every binary and
   framework, and streams the app to the phone over USB.
9. **Launches** through CoreDevice (`pymobiledevice3 developer core-device launch-application`, with a
   userspace tunnel for iOS 17+, so no admin rights are needed). Arguments after `--` reach the game.

### Repainting the launch screen without Xcode

A compiled storyboard (`.nib`) is binary, but Godot's launch screen is one coloured view. Its colour is stored as
three little-endian `float32` values plus a text copy (`"0.123 0.456 0.789"`). macless finds the text copy,
reads the old colour from it, and replaces both representations with your game's colour, keeping every byte in
place. See [`src/macless/nib.py`](../src/macless/nib.py).

### Why the bundle on the phone has a short, plain name

go-ios names the installed bundle after `--output`. A full Windows path there once produced a bundle called
`C:\Users\...\Game.app` on the phone, and Godot then took the backslashes for folders and couldn't find its
plugins. So macless always signs into a fresh folder with a relative name.

## What about the App Store?

App Store and TestFlight builds need an Xcode archive signed with a distribution certificate. macless doesn't do
that (yet). The usual Mac-free route is a GitHub Actions macOS runner:

1. export the Xcode project with Godot (on any OS, like `shell.yml` does);
2. on `macos-26`, `xcodebuild archive` and `xcodebuild -exportArchive` with your App Store Connect API key
   (`-allowProvisioningUpdates -authenticationKeyPath ...`), which signs and uploads in one step.

A `macless release` command that writes this workflow for you is on the roadmap.
