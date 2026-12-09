#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <iostream>
#include <map>

#include "arduino_string.h"

using std::min;

bool operator==(const String &left, const String &right) { return left.bytes() == right.bytes(); }
bool operator!=(const String &left, const String &right) { return !(left == right); }

struct Argument : String {
  Argument(const String &value) : String(value) {}
  int toInt() const { return std::atoi(c_str()); }
  float toFloat() const { return std::strtof(c_str(), nullptr); }
};

struct {
  std::map<std::string, String> args;
  bool hasArg(const char *key) const { return args.count(key) != 0; }
  Argument arg(const char *key) const { return hasArg(key) ? args.at(key) : String(); }
  void sendHeader(const char *, const char *) {}
  void send(int) {}
} server;

struct {
  std::map<std::string, double> values;
  void begin(const char *, bool) {}
  void end() {}
  void putBool(const char *key, bool value) { values[key] = value; }
  void putInt(const char *key, int value) { values[key] = value; }
  void putFloat(const char *key, float value) { values[key] = value; }
  void putULong(const char *key, unsigned long value) { values[key] = value; }
  void putString(const char *, const String &) {}
  double read(const char *key, double fallback) const { return values.count(key) ? values.at(key) : fallback; }
  bool getBool(const char *key, bool fallback) const { return read(key, fallback); }
  int getInt(const char *key, int fallback) const { return read(key, fallback); }
  float getFloat(const char *key, float fallback) const { return read(key, fallback); }
  unsigned long getULong(const char *key, unsigned long fallback) const { return read(key, fallback); }
} preferences;

struct {
  void restart() {}
} ESP;

int constrain(int value, int low, int high) { return std::max(low, min(value, high)); }
void saveHistory(bool) {}
bool saveWebUiPassword() { return true; }
void delay(int) {}
unsigned long millis() { return 1000; }
void addToLog(const String &, bool) {}

int g_theme_id, g_mqtt_port, g_timezone_offset;
bool g_sd_enable, g_sd_spy, g_serial_debug, g_mqtt_enable, g_mqtt_full, g_ha_enable;
String g_mqtt_server, g_mqtt_user, g_mqtt_pass, g_ntp_server;

#include "easy_mode_sketch.h"

int main() {
  server.args = {{"cnt", "1"}, {"easy", "on"}};
  g_charge_amps = 45.0f;
  handleSave();
  const double storedEasy = preferences.read("easy", -1);
  const double storedExpert = preferences.read("exp", -1);
  const bool savePass = storedEasy == 1 && storedExpert == 0 && g_easy_mode && !g_expert_mode &&
                        g_charge_amps == 30.0f;
  std::cout << (savePass ? "PASS" : "FAIL") << " POST easy=on: stored easy=" << storedEasy
            << ", stored exp=" << storedExpert << ", live easy=" << g_easy_mode
            << ", default charge=" << g_charge_amps << " A\n";

  // Seed enabled Easy Mode to test boot independently of a failed save.
  preferences.values = {{"cnt", 1}, {"easy", 1}, {"exp", 0}, {"chg", 45}};
  g_easy_mode = false;
  g_expert_mode = true;
  loadBootSettings();
  const bool bootPass = g_easy_mode && !g_expert_mode && g_charge_amps == 30.0f;
  std::cout << (bootPass ? "PASS" : "FAIL") << " boot with easy=1, exp=0: live easy=" << g_easy_mode
            << ", live exp=" << g_expert_mode << ", default charge=" << g_charge_amps << " A\n";

  bms[0].valid = true;
  bms[0].last_seen = millis();
  bms[0].cell_count = 15;
  bms[0].voltage = 50.0f;
  bms[0].minCellV = bms[0].maxCellV = 3.33f;
  bms[0].maxTemp = 25.0f;
  g_bms_sys_last_seen[0] = millis();
  g_bms_sys_cell_high_v[0] = 3.55f;
  g_bms_sys_module_high_v[0] = 53.25f;
  g_bms_sys_module_under_v[0] = 45.0f;
  g_bms_sys_charge_high_t[0] = 50.0f;
  g_bms_sys_discharge_low_t[0] = -20.0f;
  g_bms_sys_discharge_high_t[0] = 60.0f;
  g_bms_sys_charge_max_a[0] = 20.0f;
  g_bms_sys_discharge_max_a[0] = 40.0f;
  calculateVictronData(false);
  const bool waited = !g_easy_auto_applied && g_charge_amps == 30.0f;
  calculateVictronData();
  const float appliedCharge = g_charge_amps;
  g_bms_sys_charge_max_a[0] = 25.0f;
  calculateVictronData();
  const bool autoPass = waited && g_easy_auto_applied && appliedCharge == 18.0f &&
                        g_charge_amps == appliedCharge;
  std::cout << (autoPass ? "PASS" : "FAIL") << " complete BMS sweep: auto applied=" << g_easy_auto_applied
            << ", charge=" << appliedCharge << " A, next sweep=" << g_charge_amps << " A (expected 18 A both)\n";
  g_bms_count = 2;
  bms[1] = bms[0];
  g_bms_sys_cell_high_v[1] = g_bms_sys_cell_high_v[0];
  g_bms_sys_module_high_v[1] = g_bms_sys_module_high_v[0];
  g_bms_sys_module_under_v[1] = g_bms_sys_module_under_v[0];
  g_bms_sys_charge_max_a[1] = g_bms_sys_charge_max_a[0];
  g_bms_sys_discharge_max_a[1] = g_bms_sys_discharge_max_a[0];
  g_bms_sys_charge_low_t[1] = 24.0f;
  g_bms_sys_charge_high_t[1] = 45.0f;
  g_bms_sys_discharge_low_t[1] = 0.0f;
  g_bms_sys_discharge_high_t[1] = 30.0f;
  g_temp_mode = 1;  // A previously saved Expert preference must not mask a pack.
  bms[0].maxTemp = 30.0f;
  bms[0].temp_count = bms[1].temp_count = 1;
  bms[0].temps[0] = 30.0f;
  bms[1].temps[0] = 25.0f;
  calculateVictronData();
  const float withoutFreshCharge = victronData.maxChargeCurrent;
  g_bms_sys_last_seen[1] = millis();  // The stricter pack responds after auto-apply.
  calculateVictronData();
  const bool multiPass = withoutFreshCharge > 0 && victronData.maxChargeCurrent == 0.0f &&
                         victronData.maxDischargeCurrent == 0.0f;
  std::cout << (multiPass ? "PASS" : "FAIL") << " second pack gains fresh stricter limits: CCL="
            << withoutFreshCharge << " -> " << victronData.maxChargeCurrent
            << " A, DCL=" << victronData.maxDischargeCurrent << " A (expected both 0 A)\n";
  bms[0].temps[0] = bms[0].maxTemp = 27.0f;
  bms[1].temps[0] = bms[1].maxTemp = 27.0f;
  g_bms_sys_cell_high_v[1] = 3.45f;
  calculateVictronData();
  const float belowCutoff = victronData.maxChargeCurrent;
  bms[1].maxCellV = 3.44f;
  calculateVictronData();
  const bool cellPass = belowCutoff > 0 && victronData.maxChargeCurrent == 0.0f;
  std::cout << (cellPass ? "PASS" : "FAIL") << " second pack cell above its buffered cutoff: CCL="
            << belowCutoff << " -> " << victronData.maxChargeCurrent << " A (expected 0 A)\n";
  return !(savePass && bootPass && autoPass && multiPass && cellPass);
}
