#!/usr/bin/env python3
"""Start a personal, loopback-only workspace."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from studio.server import main


def background():
    """Keep a WSL process independent of its launching terminal."""
    folder = Path(__file__).resolve().parent / "data"
    if folder.resolve() != folder:
        raise SystemExit("Refusing redirected output")
    folder.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, prefix="server-", suffix=".log", delete=False) as out:
        args = [sys.executable, "-B", str(Path(__file__).resolve())]
        args.extend(arg for arg in sys.argv[1:] if arg != "--background")
        proc = subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT)
        print(f"PID {proc.pid} · {out.name}", flush=True)
        while proc.poll() is None:
            log = Path(out.name).read_text()
            if "http://localhost:" in log:
                print(log.strip())
                return
            time.sleep(.2)
        raise SystemExit(Path(out.name).read_text() or "Server exited")


if __name__ == "__main__":
    if "--background" in sys.argv and not ({"-h","--help"} & set(sys.argv)):
        background()
    else:
        main()
