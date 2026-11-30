#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <iterator>

#include "arduino_string.h"

static unsigned long now = 2000;
static unsigned long millis() { return now; }
static String errorLog;
static void addToLog(String msg, bool error) {
  if (error) errorLog = msg;
}

#include "spike_filter_paths.h"

static void appendByte(String &frame, uint8_t value) {
  const char hex[] = "0123456789ABCDEF";
  frame += hex[value >> 4];
  frame += hex[value & 0xF];
}

static void appendWord(String &frame, uint16_t value) {
  appendByte(frame, value >> 8);
  appendByte(frame, value & 0xFF);
}

static String frame(bool spike, int voltage, int current, int remaining) {
  String raw = "D07C00";
  const int cells = spike ? 15 : 16;
  appendByte(raw, cells);
  for (int i = 0; i < cells; ++i) {
    appendWord(raw, spike ? (i == 1 ? 3600 : 3000) : (i == 0 ? 3100 : 3050));
  }
  appendByte(raw, spike ? 1 : 2);
  appendWord(raw, spike ? 2629 : 2977);
  if (!spike) appendWord(raw, 2951);
  appendWord(raw, current);
  appendWord(raw, voltage);
  appendWord(raw, remaining);
  appendByte(raw, 0);
  appendWord(raw, 10000);
  appendWord(raw, 0);
  return raw;
}

int main(int argc, char **argv) {
  assert(argc == 2);
  parseTopband(frame(false, 5000, 1000, 5000), 0);
  const BMSData accepted = bms[0];
  assert(errorLog.length() == 0);
  assert(accepted.valid && accepted.last_seen == now && accepted.voltage == 50.0f);
  assert(accepted.current == 10.0f && accepted.soc == 50);
  assert(accepted.maxCellV == 3.1f && accepted.maxTemp == 24.6f);
  assert(g_detected_cells == 16 && accepted.cell_count == 16 && accepted.temp_count == 2);

  const struct { const char *reason; int voltage; int current; int remaining; } cases[] = {
    {"Voltage", 5600, 1000, 5000},
    {"Current", 5000, 26100, 5000},
    {"SOC", 5000, 1000, 8000},
  };
  bool passed = true;
  for (const auto &test : cases) {
    ++now;
    errorLog = String();
    bms[0] = accepted;
    g_detected_cells = 16;
    parseTopband(frame(true, test.voltage, test.current, test.remaining), 0);
    const String expected = String("Spike Filter: ") + test.reason + " jump BMS0";
    assert(errorLog.bytes() == expected.bytes());

    const BMSData &actual = bms[0];
    assert(actual.valid == accepted.valid && actual.last_seen == accepted.last_seen);
    assert(actual.voltage == accepted.voltage && actual.current == accepted.current);
    assert(actual.soc == accepted.soc && actual.soh == accepted.soh);
    assert(actual.rem_ah == accepted.rem_ah && actual.full_ah == accepted.full_ah);
    const bool unchanged = g_detected_cells == 16 &&
        actual.cell_count == accepted.cell_count && actual.temp_count == accepted.temp_count &&
        actual.maxCellV == accepted.maxCellV && actual.minCellV == accepted.minCellV &&
        actual.avgCellV == accepted.avgCellV && actual.maxCellIdx == accepted.maxCellIdx &&
        actual.minCellIdx == accepted.minCellIdx &&
        actual.maxTemp == accepted.maxTemp && actual.avgTemp == accepted.avgTemp &&
        std::equal(std::begin(actual.cells), std::end(actual.cells), std::begin(accepted.cells)) &&
        std::equal(std::begin(actual.temps), std::end(actual.temps), std::begin(accepted.temps));
    std::printf("%s %s: %s; cell max %.2f -> %.2f V, temp max %.1f -> %.1f C\n",
                unchanged ? "PASS" : "FAIL", argv[1], expected.bytes().c_str(),
                accepted.maxCellV, actual.maxCellV, accepted.maxTemp, actual.maxTemp);
    passed &= unchanged;
  }
  return passed ? 0 : 1;
}
