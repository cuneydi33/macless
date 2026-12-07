# Building your own app shell

The prebuilt shells are Godot's official engine, unchanged. Build your own when you need:

- a Godot version that has no prebuilt shell yet;
- a **custom engine build** (your own C++ modules or patches);
- plugins that ship **static libraries** (`.a`), which have to be linked into the engine binary;
- to not depend on anyone else's binaries.

## In a fork (no Mac needed)

1. Fork this repository on GitHub.
2. If you need plugins or engine changes, edit [`shell/project`](../shell/project) (for example, add the plugin's
   `addons/` folder and enable it in `export_presets.cfg`), or change the workflow to use your own export
   template.
3. **Actions → App shell → Run workflow**, and enter the Godot version (`4.7.2-stable`).
4. When it finishes, your fork has a release `shell-4.7.2-stable`. Use it with:

   ```powershell
   $env:MACLESS_SHELL_REPO = "your-name/macless"
   macless run
   ```

   Or download the zip and pass it directly: `macless run --shell macless-shell-4.7.2-stable.zip`.

GitHub's macOS runners are free for public repositories. In a private repository they use your Actions minutes
(a run takes about 10–15 minutes).

## On a Mac

Export any Godot project for iOS, archive it unsigned, and hand macless the `.app`:

```bash
godot --headless --path shell/project --export-release iOS build/MaclessShell.ipa
xcodebuild -project build/MaclessShell.xcodeproj -scheme MaclessShell -configuration Release \
  -destination 'generic/platform=iOS' -archivePath build/Shell.xcarchive archive CODE_SIGNING_ALLOWED=NO
```

Then: `macless run --shell build/Shell.xcarchive/Products/Applications/MaclessShell.app`.

## What macless expects from a shell

- An `.app` folder (or a `.zip`/`.ipa` with one inside) built from a Godot iOS export, unsigned or signed (the old
  signature is dropped).
- Its `Info.plist` names the executable; macless renames it after the game.
- A `.pck` inside is ignored and replaced.
- If its launch storyboard has a solid colour, macless repaints it with the game's colour.
- An optional `shell.json` next to the `.app` (`{"godot": "4.7.2-stable"}`) lets macless warn about version
  mismatches.
