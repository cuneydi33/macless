"""The iPhone over USB: finding it, installing (go-ios), launching, logs and files (pymobiledevice3).

Both tools speak Apple's USB protocols directly. On Windows they need Apple's USB driver, which comes with the
"Apple Devices" app from the Microsoft Store (or iTunes). On Linux they need usbmuxd.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from macless.console import MaclessError, debug, info

DRIVER_HINT = ("On Windows, install Apple's USB driver: the free \"Apple Devices\" app from the Microsoft Store "
               "(or iTunes). On Linux, install usbmuxd. Then plug the iPhone in, unlock it and tap Trust.")


@dataclass
class Device:
    udid: str
    name: str
    model: str
    ios: str

    @property
    def ios_major(self) -> int:
        try:
            return int(self.ios.split(".")[0])
        except ValueError:
            return 0

    def __str__(self) -> str:
        return f"{self.name} ({self.model}, iOS {self.ios})"


def _pmd_env(udid: str | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    if udid:
        env["PYMOBILEDEVICE3_UDID"] = udid
    return env


def pmd(args: list[str], udid: str | None = None, capture: bool = True, timeout: float | None = None):
    """Run a pymobiledevice3 command (as a module of this same Python, so its version is the one we installed)."""
    cmd = [sys.executable, "-m", "pymobiledevice3", *args]
    debug("pymobiledevice3 " + " ".join(args))
    if not capture:
        return subprocess.run(cmd, env=_pmd_env(udid))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=_pmd_env(udid), timeout=timeout)


def _last_line(r: subprocess.CompletedProcess) -> str:
    lines = (r.stderr or "").strip().splitlines() or (r.stdout or "").strip().splitlines()
    return lines[-1] if lines else f"exit code {r.returncode}"


def list_devices() -> list[Device]:
    try:
        r = pmd(["usbmux", "list"], timeout=30)
    except subprocess.TimeoutExpired:
        raise MaclessError("Talking to the iPhone timed out.", hint=DRIVER_HINT) from None
    if r.returncode != 0:
        raise MaclessError(f"Couldn't list USB devices: {_last_line(r)}", hint=DRIVER_HINT)
    try:
        raw = json.loads(r.stdout or "[]")
    except ValueError:
        raise MaclessError(f"Unexpected answer from pymobiledevice3: {r.stdout[:200]}") from None
    seen: dict[str, Device] = {}
    for d in raw:
        udid = d.get("UniqueDeviceID") or d.get("Identifier") or ""
        # USB only: a phone also listed over Wi-Fi (network pairing) shows up twice, and installs need the cable.
        if udid and d.get("ConnectionType", "USB") == "USB":
            seen[udid] = Device(udid=udid, name=d.get("DeviceName", "iPhone"), model=d.get("ProductType", ""),
                                ios=d.get("ProductVersion", ""))
    return list(seen.values())


def pick_device(udid: str | None = None) -> Device:
    devices = list_devices()
    if udid:
        for d in devices:
            if d.udid.lower() == udid.lower():
                return d
        raise MaclessError(f"No iPhone with UDID {udid} is plugged in.", hint=DRIVER_HINT)
    if not devices:
        raise MaclessError("No iPhone found over USB.", hint=DRIVER_HINT)
    if len(devices) > 1:
        names = "\n    ".join(f"{d.udid}  {d}" for d in devices)
        raise MaclessError(f"More than one iPhone is plugged in:\n    {names}", hint="Pick one with --udid.")
    return devices[0]


def developer_mode(device: Device) -> bool | None:
    """True/False when the phone answers, None when it can't say (older iOS, locked...)."""
    r = pmd(["amfi", "developer-mode-status"], udid=device.udid, timeout=30)
    out = (r.stdout or "").strip().lower()
    if r.returncode == 0 and out in ("true", "false"):
        return out == "true"
    return None


DEVELOPER_MODE_HINT = ("Turn on Developer Mode: iPhone Settings → Privacy & Security → Developer Mode → On, then "
                       "restart the phone and confirm. (The switch appears after the first install; "
                       "`macless doctor --fix` can make it appear.)")


def reveal_developer_mode(device: Device) -> None:
    pmd(["amfi", "reveal-developer-mode"], udid=device.udid, timeout=30)


# --- installing (go-ios) ------------------------------------------------------------------------------------------


def find_go_ios() -> str:
    for name in ("ios", "go-ios"):
        p = shutil.which(name)
        if p:
            return p
    raise MaclessError("go-ios isn't installed (it signs and installs the app).",
                       hint="Install it with `npm install -g go-ios` (needs Node.js), or download the binary from "
                            "https://github.com/danielpaulus/go-ios/releases and put it on your PATH.")


def _go_ios_messages(text: str) -> list[str]:
    msgs = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            msg = obj.get("msg") or obj.get("err") or obj.get("error") or ""
            if obj.get("err") and obj.get("msg"):
                msg = f"{obj['msg']}: {obj['err']}"
            if msg:
                msgs.append(str(msg))
        except ValueError:
            msgs.append(line)
    return msgs


def sign_and_install(app: Path, p12: Path, password: str, profile: Path, device: Device, install: bool = True) -> Path:
    """Sign `app` with the development certificate and profile, and install it on the phone (go-ios)."""
    go_ios = find_go_ios()
    work = app.parent / "signed"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    # The output name must be relative and end in .app: go-ios names the bundle on the phone after it, and a Windows
    # path there ("C:\...") makes Godot look for its plugins in folders that don't exist.
    out_name = app.name
    cmd = [go_ios, "sign", "app", f"--path={app}", f"--p12file={p12}", f"--profile={profile}",
           f"--p12password={password}", f"--output={out_name}", f"--udid={device.udid}"]
    if install:
        cmd.append("--install")
    env = dict(os.environ)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(k, None)  # go-ios asks its local agent over HTTP; a system proxy breaks that
    r = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    # Never echo the command line: it holds the certificate's password.
    log = (r.stdout + "\n" + r.stderr).replace(password, "***")
    debug(log[-3000:])
    if r.returncode != 0:
        msgs = _go_ios_messages(log)[-6:]
        joined = " ".join(msgs).lower()
        hint = "Is the iPhone plugged in and unlocked?"
        if "developer mode" in joined or "0xe800008a" in joined:
            hint = DEVELOPER_MODE_HINT
        elif "provision" in joined or "0xe8008015" in joined or "0xe800801c" in joined:
            hint = "The profile doesn't cover this iPhone or app. Run `macless install --fresh-profile`."
        elif "space" in joined:
            hint = "The iPhone is out of storage."
        raise MaclessError("Signing/installing failed:\n    " + "\n    ".join(msgs or [f"exit {r.returncode}"]),
                           hint=hint)
    return work / out_name


# --- launching, logs, files (pymobiledevice3) ---------------------------------------------------------------------


def _mount_developer_image(device: Device) -> None:
    r = pmd(["mounter", "auto-mount"], udid=device.udid, timeout=300)
    debug(_last_line(r))


def launch(device: Device, bundle_id: str, args: list[str] | None = None) -> None:
    """Start the game (killing a running copy). Extra args reach Godot as user arguments (OS.get_cmdline_user_args)."""
    args = list(args or [])
    if device.ios_major and device.ios_major < 17:
        # Before iOS 17 there's no CoreDevice; go-ios launches through the developer disk image instead.
        cmd = [find_go_ios(), "launch", bundle_id, "--kill-existing", f"--udid={device.udid}"]
        cmd += [f"--arg={a}" for a in args]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        if r.returncode != 0:
            raise MaclessError(f"Couldn't launch {bundle_id}: {' '.join(_go_ios_messages(r.stdout + r.stderr)[-2:])}",
                               hint="Unlock the iPhone and try again (`ios image auto` mounts the developer image).")
        return
    # CoreDevice, never `developer dvt launch`: that one ties the game's stdout to a pipe nobody reads after this
    # command exits, and a game that prints a lot then freezes on a full pipe after a few minutes.
    cmd = ["developer", "core-device", "launch-application", "--kill-existing", "--userspace", "--", bundle_id]
    if args:
        cmd += ["--", *args]
    r = pmd(cmd, udid=device.udid, timeout=180)
    if r.returncode != 0 and re.search(r"(?i)developer\s*disk\s*image|ddi|mount", (r.stderr or "") + (r.stdout or "")):
        info("Mounting the developer disk image (first launch only)…")
        _mount_developer_image(device)
        r = pmd(cmd, udid=device.udid, timeout=180)
    if r.returncode != 0:
        msg = _last_line(r)
        hint = "Unlock the iPhone and try again."
        if "developer mode" in msg.lower():
            hint = DEVELOPER_MODE_HINT
        raise MaclessError(f"Couldn't launch {bundle_id}: {msg}", hint=hint)


def logs(device: Device, process: str, match: str | None = None, everything: bool = False) -> int:
    """Stream the game's log. By default only its own lines (Godot's print/printerr, engine errors), not the
    chatter of the iOS frameworks it loads (CoreMotion, Metal ...); `everything` shows those too."""
    cmd = [sys.executable, "-m", "pymobiledevice3", "syslog", "live", "-pn", process]
    if match:
        cmd += ["-m", match]
    # "2026-12-07 20:25:26.90 Game{Game}[123] <INFO>: text": the {image} is the game's own binary for Godot's lines,
    # a framework for the rest. HangTracer's "Hang detected" lines stay too: they matter for games.
    name = re.escape(process)
    own = re.compile(r"^\S+ (\d\d:\d\d:\d\d)\.\d+ " + name + r"(?:\{" + name + r"\}|\{HangTracer\}(?=.*Hang detected))?"
                     r"\[\d+\] <(\w+)>: (.*)$")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", env=_pmd_env(device.udid))
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip("\n")
            if everything:
                print(line, flush=True)
                continue
            m = own.match(line)
            if m:
                level = m.group(2)
                print(f"{m.group(1)} {m.group(3)}" if level in ("NOTICE", "INFO") else
                      f"{m.group(1)} [{level.lower()}] {m.group(3)}", flush=True)
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 0


def files(device: Device, bundle_id: str, action: str, args: list[str]) -> None:
    """ls / pull / push inside the game's Documents folder (Godot's user://)."""
    import asyncio

    def phone(path: str) -> str:
        return "/Documents/" + path.replace("\\", "/").strip("/")

    if action == "ls" and len(args) <= 1:
        job = ("ls", phone(args[0] if args else ""), "")
    elif action == "pull" and len(args) == 2:
        job = ("pull", phone(args[0]), str(Path(args[1]).resolve()))
    elif action == "push" and len(args) == 2:
        job = ("push", str(Path(args[0]).resolve()), phone(args[1]))
    else:
        raise MaclessError("Usage: macless files ls [PHONE_DIR] | pull PHONE_PATH LOCAL | push LOCAL PHONE_PATH",
                           hint="Phone paths start at the game's user:// folder.")
    try:
        result = asyncio.run(_afc(device.udid, bundle_id, *job))
    except Exception as e:  # pymobiledevice3's errors vary by version; show them as they are
        raise MaclessError(f"files {action} failed: {e}",
                           hint=f"Is {bundle_id} installed with macless (a development build)?") from None
    if action == "ls":
        for n in sorted(result):
            print(n)
    else:
        print(f"{action}ed {job[1]} -> {job[2]}")


async def _afc(udid: str, bundle_id: str, op: str, a: str, b: str):
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.house_arrest import HouseArrestService

    async def maybe(x):
        return await x if hasattr(x, "__await__") else x

    lockdown = await maybe(create_using_usbmux(serial=udid))
    service = await maybe(HouseArrestService.create(lockdown, bundle_id))
    try:
        if op == "ls":
            return list(await maybe(service.listdir(a)))
        if op == "pull":
            return await maybe(service.pull(a, b))
        return await maybe(service.push(a, b))
    finally:
        close = getattr(service, "close", None)
        if close:
            await maybe(close())
