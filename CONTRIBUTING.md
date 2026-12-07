# Contributing to macless

Thanks for helping! The most useful contributions right now:

- **Test reports from Linux** and from devices other than recent iPhones (iPads, older iOS).
- **New Godot versions**: if a shell is missing, open a
  [Godot version request](https://github.com/cuneydi33/macless/issues/new?template=godot_version.yml).
- **Bug reports** with the output of `macless doctor` and the failing command run with `-v`.
- **Pull requests** for anything in the [issues](https://github.com/cuneydi33/macless/issues), especially the
  ones labelled `good first issue`.

## Development setup

```powershell
git clone https://github.com/cuneydi33/macless
cd macless
python -m venv .venv
.venv\Scripts\activate          # Linux: source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check .
```

The unit tests need no phone, no Apple account and no Godot. To try a change end to end, run it against
[`examples/hello`](examples/hello) with an iPhone plugged in:

```powershell
cd examples\hello
macless init
macless run -v
```

## Layout

| File | Job |
|---|---|
| `src/macless/cli.py` | The commands and their options |
| `src/macless/project.py` | Reading a Godot project and `macless.toml` |
| `src/macless/godot.py` | Godot's config format, finding the editor, exporting, icons |
| `src/macless/appstore.py` | The App Store Connect API client |
| `src/macless/signing.py` | Certificate, device registration, provisioning profiles |
| `src/macless/shell.py` | Downloading shells and assembling the game's `.app` / `.ipa` |
| `src/macless/nib.py` | Repainting the compiled launch screen |
| `src/macless/device.py` | USB: go-ios (sign + install) and pymobiledevice3 (launch, logs, files) |
| `shell/` + `.github/workflows/shell.yml` | Building the app shells |

## Guidelines

- Keep the CLI friendly: every error a user can hit should say what to do about it (`MaclessError(msg, hint=...)`).
- Never print or log secrets: the `.p8` key, the certificate password, or tokens.
- Add a test for each fix where a test is possible.
- One topic per pull request. Describe what you tested, and on which device and OS.

By contributing you agree that your contributions are licensed under the MIT license, and you agree to follow the
[code of conduct](CODE_OF_CONDUCT.md).
