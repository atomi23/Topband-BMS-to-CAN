#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
sources = [pathlib.Path(path) for path in sys.argv[1:]] or sorted(root.glob("TopbandV2_07_*.ino"))


def extract_sketch(source):
    text = source.read_text()

    def section(start, end):
        return re.search(r"^" + start + r"[\s\S]*?(?=^" + end + ")", text, re.M)[0]

    setup = section(r"void setup\(\)", r"}")
    settings = re.search(
        r'^    preferences.begin\("gateway", false\);[\s\S]*?(?=^    g_mqtt_server = preferences.getString)',
        setup, re.M,
    )[0]
    return "\n".join([
        re.search(r"^#define MAX_BMS\s+\d+", text, re.M)[0],
        section("int g_bms_count =", "unsigned long last_poll_time"),
        section("bool can_error_flag", "struct TBFrame"),
        section("struct TBSysParam", "struct TBAlarmInfoParsed"),
        section("uint64_t g_bms_alarm_bits", "// --- HELPERS ---"),
        section("const uint64_t TB_CRITICAL_ALARM_MASK", "bool tbHasCriticalAlarm"),
        section("void tbBuildAutoCfgSuggestion", "bool tbSystemParamPlausible"),
        section("float calcFactor", "void sendCanFrame"),
        section(r"void handleSave\(\)", "void handleData"),
        'void loadBootSettings() {\n' + settings + '    preferences.end();\n}\n',
    ])


passed = True
with tempfile.TemporaryDirectory(prefix="easy-mode-") as directory:
    build = pathlib.Path(directory)
    binary = build / "easy_mode"
    for source in sources:
        print(source.name, flush=True)
        (build / "easy_mode_sketch.h").write_text(extract_sketch(source))
        subprocess.run(["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-misleading-indentation", "-I", str(build),
                        str(root / "test/easy_mode.cpp"), "-o", str(binary)], check=True)
        if subprocess.run([str(binary)]).returncode != 0:
            passed = False

sys.exit(not passed)
