#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_07_*.ino"))

passed = True
with tempfile.TemporaryDirectory(prefix="mqtt-password-") as directory:
    build = pathlib.Path(directory)
    binary = build / "mqtt_password"
    for source in sources:
        print(source.name, flush=True)
        handler = re.search(r"^void handleSave\(\) \{.*?^}", source.read_text(), re.M | re.S).group()
        (build / "save_handler.h").write_text(handler + "\n")
        subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(build), str(root / "test/mqtt_password.cpp"), "-o", str(binary)], check=True)
        if subprocess.run([str(binary)]).returncode != 0:
            passed = False

sys.exit(not passed)
