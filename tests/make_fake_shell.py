"""Write a stand-in app shell (no real engine inside) for CI runs that have no prebuilt shell to download.

    python tests/make_fake_shell.py /tmp/FakeShell.app
"""

import plistlib
import struct
import sys
from pathlib import Path


def make(app: Path) -> Path:
    (app / "Launch Screen.storyboardc").mkdir(parents=True, exist_ok=True)
    (app / "MaclessShell").write_bytes(b"\xcf\xfa\xed\xfe not a real engine")
    color = (0.123, 0.456, 0.789)
    nib = b"NIBArchive" + b"".join(struct.pack("<f", c) for c in color) + b"%.3f %.3f %.3f" % color
    (app / "Launch Screen.storyboardc" / "view.nib").write_bytes(nib)
    info = {"CFBundleExecutable": "MaclessShell", "CFBundleIdentifier": "dev.macless.shell",
            "UILaunchStoryboardName": "Launch Screen"}
    (app / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
    return app


if __name__ == "__main__":
    print(make(Path(sys.argv[1])))
