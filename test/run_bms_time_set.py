#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_03_*.ino"))

passed = True
with tempfile.TemporaryDirectory(prefix="bms-time-set-") as directory:
    build = pathlib.Path(directory)
    binary = build / "bms_time_set"
    for source in sources:
        print(source.name, flush=True)
        text = source.read_text()
        (build / "bms_time_set_paths.h").write_text("\n".join([
            re.search(r"^struct TBDate \{.*?^\};", text, re.M | re.S).group(),
            *re.findall(r"^bool readLocalTime\([^\n]+\) \{.*?^\}", text, re.M | re.S),
            re.search(r"^bool svcParseBmsId\(int &id\) \{.*?^\}", text, re.M | re.S).group(),
            re.search(r"^void handleServiceBmsTimeSet\(\) \{.*?^\}", text, re.M | re.S).group(),
        ]) + "\n")
        subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(build), str(root / "test/bms_time_set.cpp"), "-o", str(binary)], check=True)
        if subprocess.run([str(binary)]).returncode != 0:
            passed = False

sys.exit(not passed)
