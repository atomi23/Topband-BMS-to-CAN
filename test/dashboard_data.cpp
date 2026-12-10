#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <ctime>
#include <iostream>
#include <string>

#include "arduino_string.h"

struct {
  void send(int, const char *, const String &body) { std::cout << body.bytes() << '\n'; }
} server;
time_t fake_epoch = 0;
time_t time(time_t *out) {
  if (out) *out = fake_epoch;
  return fake_epoch;
}
bool readLocalTime(struct tm *t, time_t now) { return now && gmtime_r(&now, t); }
bool readLocalTime(struct tm *t) { return readLocalTime(t, time(nullptr)); }
bool getLocalTime(struct tm *t) { return readLocalTime(t); }
unsigned long millis() { return 0; }
std::string getTimeStr() { return "00:00:00"; }
void addToLog(String, bool) {}

const int FILE_APPEND = 1;
struct File {
  bool writable;
  bool shortWrite;
  explicit operator bool() const { return writable; }
  size_t write(const uint8_t *, size_t size) { return shortWrite && size > 0 ? size - 1 : size; }
  size_t printf(const char *format, ...) {
    va_list args;
    va_start(args, format);
    int length = vsnprintf(nullptr, 0, format, args);
    va_end(args);
    return length > 0 ? write(nullptr, static_cast<size_t>(length)) : 0;
  }
  void close() {}
};
struct {
  void begin(int, int, int, int) {}
} SPI;
struct {
  int mounts = 0;
  bool cardPresent = true;
  bool writable = true;
  bool shortWrite = false;
  bool begin(int) { ++mounts; return cardPresent; }
  File open(const char *, int) { return {writable, shortWrite}; }
} SD;

struct {
  int activePacks = 1;
  float totalCurrent = 30, totalPower = 1500, avgSOC = 80, avgSOH = 100, avgVoltage = 50,
        remainCapacity = 80, totalCapacity = 100, avgTemp = 22, maxChargeCurrent = 50,
        maxDischargeCurrent = 100;
} victronData;
struct {
  bool valid;
  unsigned long last_seen = 0;
  int soc = 80, soh = 100, temp_count = 7, cell_count = 16;
  float current = 30, voltage = 50, minCellV = 3.120f, maxCellV = 3.135f, avgTemp = 22,
        temps[7] = {21, 22, 22, 23, 25, 20, 24}, cells[16];
} bms[2];

const int HISTORY_LEN = 960;
int g_bms_count = 2, g_force_cell_count, g_temp_mode, g_can_protocol, g_theme_id,
    g_timezone_offset, g_mqtt_port, g_soc_source_mode, alarm_flags, historyIdx;
unsigned long g_auto_balance_last_ts;
float g_runtime_cvl, g_cvl_voltage, g_runtime_proto_ccl_cap, g_runtime_proto_dcl_cap,
    g_maint_target_v, g_charge_amps, g_discharge_amps, g_safe_volt, g_safe_cell,
    g_tc_min, g_tc_max, g_td_min, g_td_max, g_safe_drift;
int32_t powerHistory[HISTORY_LEN];
int historyCount;
unsigned long historyLastTs;
bool g_victron_enable = true, g_runtime_proto_uv_hit, g_maint_charge_mode,
    g_runtime_auto_balance_due, g_expert_mode, g_serial_debug, g_sd_spy, g_sd_enable,
    g_mqtt_enable, g_mqtt_full, g_ha_enable, g_auto_balance_enable, g_easy_mode,
    g_setup_done = true, can_error_flag, sd_ok, sd_error_flag, simulation_active;
String g_ntp_server = "pool.ntp.org", g_mqtt_server = "broker",
    g_mqtt_user, g_web_ui_pass, debug_log, debug_can_status = "CAN OK";

#include "dashboard_data_paths.h"

int main(int argc, char **argv) {
  if (const char *password = std::getenv("TOPBAND_TEST_WEB_PASSWORD")) g_web_ui_pass = password;
  if (argc > 1 && std::string(argv[1]) == "sd") {
    initSD();
    handleData();
    g_sd_spy = true;
    initSD();
    handleData();
    g_sd_spy = false;
    g_sd_enable = true;
    SD.cardPresent = false;
    initSD();
    handleData();
    SD.cardPresent = true;
    initSD();
    writeLogToSD();
    handleData();
    SD.shortWrite = true;
    writeLogToSD();
    handleData();
    sd_error_flag = false;
    SD.writable = false;
    writeLogToSD();
    handleData();
    std::cout << SD.mounts << '\n';
    return 0;
  }
  bms[0].valid = false;
  bms[1].valid = true;
  for (int c = 0; c < 16; ++c) bms[1].cells[c] = 3.120f + (c % 4) * 0.005f;
  if (argc > 1 && std::string(argv[1]) == "clock") {
    // Full ring sampled every 180 s up to 2026-11-29 10:00:00 UTC, then polled without new samples.
    const time_t last_sample = 1795946400;
    for (int i = 0; i < HISTORY_LEN; ++i) {
      fake_epoch = last_sample - (HISTORY_LEN - 1 - i) * 180;
      victronData.totalPower = static_cast<int32_t>(1500 * std::sin(i / 80.0));
      updateHistory();
    }
    for (int seconds_since_sample : {5, 65, 175}) {
      fake_epoch = last_sample + seconds_since_sample;
      handleData();
    }
    fake_epoch = last_sample + 180;
    updateHistory();
    fake_epoch += 5;
    handleData();
    return 0;
  }
  if (argc > 1 && std::string(argv[1]) == "partial") {
    for (float sample : {1200.0f, 0.0f, -800.0f}) {
      victronData.totalPower = sample;
      updateHistory();
    }
  } else {
    for (int i = 0; i < HISTORY_LEN; ++i) {
      victronData.totalPower = static_cast<int32_t>(1500 * std::sin(i / 80.0));
      updateHistory();
    }
  }
  victronData.totalPower = 1500;
  handleData();
  if (argc > 1 && std::string(argv[1]) == "can_fault") {
    can_error_flag = true;
    debug_can_status = "TX ERR";
    handleData();
  }
}
