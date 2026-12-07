<div align="center">

# macless

**Put your Godot game on a real iPhone from Windows or Linux. No Mac. No Xcode. One command.**

[![CI](https://github.com/cuneydi33/macless/actions/workflows/ci.yml/badge.svg)](https://github.com/cuneydi33/macless/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/cuneydi33/macless?filter=v*)](https://github.com/cuneydi33/macless/releases)
[![Godot 4](https://img.shields.io/badge/Godot-4.x-478cbf.svg)](https://godotengine.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

<img src="docs/images/macless-run.svg" alt="macless run: from a Windows terminal to a game running on an iPhone in 25 seconds" width="720">

<img src="docs/images/hello-on-iphone.png" alt="The example game running on an iPhone 16 Pro Max at 120 fps, installed from Windows" width="720">

*The [example project](examples/hello), built on Windows, running on an iPhone 16 Pro Max at 120 fps.*

</div>

---

Godot runs on Windows and Linux, and so do most indie developers. But testing on an iPhone has always meant
borrowing a Mac, renting one in the cloud, or waiting for a CI build and TestFlight every time you change a line.

**macless** skips all of that. It exports your game from the editor you already have, signs it with your Apple
developer account, and installs it over USB. The first run takes a minute; after that a change goes from your
editor to your phone in **about 25 seconds**.

```powershell
pip install git+https://github.com/cuneydi33/macless
macless setup      # once: connect your Apple developer account
macless init       # once per game
macless run        # every time: export → sign → install → launch
```

## What you get

- **A real device build in one command.** `macless run` exports, signs, installs and starts the game. Pass
  arguments to your game with `macless run -- --level 3`.
- **No Mac, ever.** Not for setup, not for certificates, not for builds. The certificate and provisioning
  profiles are made through Apple's official App Store Connect API, from your PC.
- **Live logs from the phone.** `macless logs` streams your `print()` output and engine errors, without the
  noise from iOS's own frameworks.
- **Your game's files over USB.** `macless files ls / pull / push` reads and writes the game's `user://` folder:
  saves, logs, benchmark results.
- **Your game, from the first frame.** The launch screen is your game's own background colour and the home-screen
  icon is your project's icon. Players never see a placeholder or an engine logo.
- **Free Apple ID? That works too.** `macless ipa` builds an unsigned `.ipa` you can install with
  [Sideloadly](https://sideloadly.io) or [AltStore](https://altstore.io).
- **A `doctor` that tells you what's wrong.** Every check comes with the exact fix.
- **GDExtensions** with iOS dynamic libraries (`.framework` / `.xcframework`) are bundled automatically.

## How it works

An iOS build of a Godot game is two separate things:

1. **The engine**: native code that needs Xcode to compile. It is the same for every game, and only changes
   when the Godot version does.
2. **The game pack** (`.pck`): your scripts, scenes and assets. Godot exports it on any OS.

So the part that needs a Mac only has to happen **once per Godot version, for everyone**. This repository's CI
compiles Godot's official iOS export template on GitHub's macOS runners and publishes it as an unsigned *app
shell*. On your PC, macless puts your pack, name, icon and colours into that shell, signs the result with your
own certificate, and installs it.

```mermaid
flowchart LR
    subgraph once["Once per Godot version (GitHub Actions, macOS)"]
        T[Godot's official<br>iOS template] --> X[Xcode] --> S[Unsigned app shell<br>on GitHub Releases]
    end
    subgraph pc["Every run, on your Windows/Linux PC"]
        G[Your Godot project] -->|godot --export-pack| P[Game pack]
        S -->|downloaded once| A[Your game's .app]
        P --> A
        K[App Store Connect API<br>certificate + profile] --> SI[Sign]
        A --> SI -->|USB| I[📱 iPhone]
    end
```

Signing and installing use [go-ios](https://github.com/danielpaulus/go-ios); launching, logs and files use
[pymobiledevice3](https://github.com/doronz88/pymobiledevice3). Both speak Apple's USB protocols directly, so no
Apple software is needed beyond the USB driver. More: [docs/how-it-works.md](docs/how-it-works.md).

## Requirements

| | |
|---|---|
| **Computer** | Windows 10/11 (tested) or Linux (should work; [reports welcome](https://github.com/cuneydi33/macless/issues)) |
| **Godot** | 4.x, any renderer, GDScript projects. [Prebuilt shells](https://github.com/cuneydi33/macless/releases) are listed by version |
| **iPhone / iPad** | iOS 16 or newer, with [Developer Mode](docs/troubleshooting.md#developer-mode) on |
| **Apple account** | The [Apple Developer Program](https://developer.apple.com/programs/) for `macless run` ($99/year). A free Apple ID works with `macless ipa` + Sideloadly (apps expire after 7 days) |
| **Tools** | Python 3.11+, [go-ios](https://github.com/danielpaulus/go-ios) (`npm install -g go-ios`), and on Windows Apple's USB driver: the free [Apple Devices](https://apps.microsoft.com/detail/9np83lwlpz9k) app (or iTunes) |

## Getting started

**1. Install**

```powershell
pip install git+https://github.com/cuneydi33/macless
npm install -g go-ios
```

**2. Connect your Apple developer account** (once per computer)

Create an App Store Connect API key ([step by step, with screenshots of where to click](docs/setup.md)), then:

```powershell
macless setup
```

It asks for the key file, key ID and issuer ID. Then it makes a development certificate and registers your iPhone
if it's plugged in. If you already have a development certificate, reuse it with `--p12 FILE`.

**3. Prepare your game** (once per game)

```powershell
cd path\to\your\game
macless init
```

This adds an iOS export preset with a bundle ID, if the project has none. It also turns on ETC2/ASTC texture
import (iPhones need it) and writes an optional `macless.toml`.

**4. Run it**

Plug in the iPhone, unlock it, and:

```powershell
macless run
```

The first time, macless downloads the app shell for your Godot version and makes a provisioning profile.
Every run after that is just export, sign and install.

> **Something off?** Run `macless doctor`. It checks every piece and says how to fix what's missing.

## Commands

| Command | What it does |
|---|---|
| `macless run [-- ARGS]` | Export, install and launch. `ARGS` reach the game through `OS.get_cmdline_user_args()` |
| `macless install` | Export and install, without launching |
| `macless launch [-- ARGS]` | Start the installed game again |
| `macless logs [-m TEXT] [--all]` | Stream the game's log from the phone (Ctrl+C stops) |
| `macless files ls [DIR]` | List the game's `user://` folder on the phone |
| `macless files pull PHONE LOCAL` / `push LOCAL PHONE` | Copy files out of and into `user://` |
| `macless ipa [-o FILE]` | Build an unsigned `.ipa` (for Sideloadly/AltStore, or a teammate) |
| `macless pack` | Only export the game pack |
| `macless doctor [--fix]` | Check the whole setup |
| `macless devices` | List the iPhones plugged in |
| `macless setup` / `macless init` | One-time setup for the computer / the game |

Useful options: `--project PATH`, `--udid UDID` (several phones plugged in), `--no-pack` (reuse the last export),
`--shell PATH` (your own app shell), `--fresh-profile`, `-v` (show what's happening).

## Configuration

Everything comes from your project by default: the name from `project.godot`, the bundle ID and version from the
iOS export preset, the orientation from *Display → Window → Handheld*, the icon from *Application → Config → Icon*,
and the launch colour from the boot splash's background. To override any of it, add a `macless.toml` next to
`project.godot`:

```toml
name = "Moonwake"                  # the name under the icon
bundle_id = "com.example.moonwake"
preset = "iOS"                     # which export preset makes the pack
orientation = "landscape"          # landscape | portrait | all
icon = "res://art/icon_1024.png"   # PNG or SVG
background = "#101820"             # launch screen colour, and behind the icon
version = "0.3"
```

macless keeps its own files in `~/.macless`: the certificate, the profiles, the downloaded shells and the
builds. Set `MACLESS_HOME` to keep them somewhere else.

## FAQ

**Can I publish to the App Store or TestFlight with this?**
Not yet. macless makes *development* builds for your own registered devices, which is the inner loop of making a
game. Store builds still need an Xcode archive. A GitHub Actions macOS runner can make one for you; see
[docs/how-it-works.md](docs/how-it-works.md#what-about-the-app-store).

**Does it work with C#?**
No. Godot's C# on iOS compiles your assemblies to native code at export time, and that step needs a Mac. GDScript
(and GDExtensions with iOS dynamic libraries) work.

**What about plugins like Game Center or in-app purchases?**
GDExtension plugins that ship iOS `.framework`/`.xcframework` dynamic libraries are copied into the app
automatically. Plugins that are *static* libraries have to be linked into the engine. For those, build your own
shell (a fork of this repo can do it in one click: [docs/custom-shell.md](docs/custom-shell.md)) and pass
`--shell`. Capabilities that need entitlements (Game Center, push) also need a bundle ID with that capability
enabled on the Apple developer site.

**Is my Apple key safe?**
It never leaves your computer. macless talks only to Apple's API (`api.appstoreconnect.apple.com`) and to GitHub
to download the app shell. The certificate's private key is generated on your PC and stored in `~/.macless`.

**Is the app shell trustworthy?**
It's built in the open by [this workflow](.github/workflows/shell.yml), from Godot's official export templates,
with a SHA-256 checksum next to each download. Don't want to trust it? Fork the repo and build your own shell in
your fork, or build one on any Mac.

**Which Godot versions are supported?**
Any Godot 4 version that has a shell on the [releases page](https://github.com/cuneydi33/macless/releases).
Missing yours? [Open an issue](https://github.com/cuneydi33/macless/issues/new?template=godot_version.yml) and
it gets built, usually the same day. Your editor's version and the shell's version must match.

**Can I use it without a paid Apple developer account?**
Partly. `macless ipa` gives you an unsigned `.ipa`, and Sideloadly or AltStore can sign it with a free Apple ID
(the install then lasts 7 days). `macless run` itself needs the paid program, because Apple only offers the API it
uses to paid members.

**Linux? macOS?**
Linux should work: go-ios and pymobiledevice3 both support it (install `usbmuxd`). It hasn't been tested on a
real device yet, so a report in an issue helps. On a Mac you'd normally just use Xcode, but macless works there
too.

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md): Developer Mode, "untrusted developer", the Apple USB
driver, profile errors, a game that closes at start, and more.

## Contributing

Bug reports, Linux test reports, new Godot versions and pull requests are all welcome. See
[CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

macless stands on [Godot](https://godotengine.org), [go-ios](https://github.com/danielpaulus/go-ios) and
[pymobiledevice3](https://github.com/doronz88/pymobiledevice3).

It isn't affiliated with or endorsed by Apple or the Godot Foundation. iPhone, iPad, Xcode and App Store are
trademarks of Apple Inc. Godot is a trademark of the Godot Foundation.

## License

[MIT](LICENSE)
