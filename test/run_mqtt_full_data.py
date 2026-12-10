#!/usr/bin/env python3
import json
import pathlib
import re
import subprocess
import sys
import tempfile


root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_05_*.ino"))


def check(source, build):
    text = source.read_text()
    parts = [
        re.search(r"^#define MAX_BMS \d+", text, re.M).group(),
        re.search(r"^struct BMSData \{.*?^BMSData bms\[MAX_BMS\];", text, re.M | re.S).group(),
        re.search(r"^struct VictronType \{.*?^} victronData;", text, re.M | re.S).group(),
        "int g_bms_count = MAX_BMS;",
        "void configureBuffer() { " + re.search(r"mqtt\.setBufferSize\(\d+\);", text).group() + " }",
        re.search(r"^void sendMqttData\(\) \{.*?^}", text, re.M | re.S).group(),
    ]
    (build / "mqtt_full_data_paths.h").write_text("\n".join(parts) + "\n")
    binary = build / "mqtt_full_data"
    subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                    "-I", str(build), str(root / "test/mqtt_full_data.cpp"),
                    "-o", str(binary)], check=True)

    sizes = []
    passed = True
    for scenario in ("summary", "24", "32"):
        run = subprocess.run([str(binary), scenario], text=True, capture_output=True)
        if run.returncode:
            print(f"FAIL {source.name} ({scenario}): {(run.stdout + run.stderr).strip()}")
            passed = False
            continue
        data = json.loads(run.stdout)
        assert data["active"] == 16 and data["alarm"] == "OK"
        if scenario == "summary":
            assert "bms" not in data
        else:
            assert len(data["bms"]) == 16
            for i, pack in enumerate(data["bms"]):
                assert pack["id"] == i and pack["online"]
                assert pack["cells"] == [3.2] * int(scenario)
            sizes.append(len(run.stdout.rstrip("\n")))
    if not passed:
        return False
    for failure in ("status", "header", "payload"):
        subprocess.run([str(binary), failure], check=True, capture_output=True)
    print(f"PASS {source.name}: 16×24 and 16×32 delivered ({sizes[0]} B / {sizes[1]} B); "
          "summary and failed writes checked")
    return True


with tempfile.TemporaryDirectory(prefix="mqtt-full-data-") as directory:
    sys.exit(not all([check(source, pathlib.Path(directory)) for source in sources]))
