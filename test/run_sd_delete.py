#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_03_*.ino"))

with tempfile.TemporaryDirectory(prefix="sd-delete-") as directory:
    build = pathlib.Path(directory)
    binary = build / "sd_delete"
    failed = False
    for source in sources:
        text = source.read_text()
        paths = re.findall(r"^static constexpr char sd\w+Path\[\] = .+;", text, re.M)
        handler = re.search(r"^void handleSDDelete\(\).*?(?=^static bool publishHaDiscovery\()", text, re.M | re.S).group()
        (build / "sd_delete_paths.h").write_text("\n".join([*paths, handler]))
        subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(build), str(root / "test/sd_delete.cpp"), "-o", str(binary)], check=True)
        failed |= subprocess.run([str(binary), source.name]).returncode != 0
    sys.exit(failed)
