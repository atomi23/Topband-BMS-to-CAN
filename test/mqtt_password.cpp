#include <cstdlib>
#include <iostream>
#include <map>

#include "arduino_string.h"

bool operator!=(const String &left, const String &right) { return left.bytes() != right.bytes(); }

struct Argument : String {
  Argument(const String &value) : String(value) {}
  int toInt() const { return std::atoi(bytes().c_str()); }
  float toFloat() const { return std::strtof(bytes().c_str(), nullptr); }
};

struct {
  std::map<std::string, String> args;
  int status = 0;
  bool hasArg(const char *key) const { return args.count(key) != 0; }
  Argument arg(const char *key) const { return hasArg(key) ? args.at(key) : String(); }
  void sendHeader(const char *, const char *) {}
  void send(int code) { status = code; }
} server;

struct {
  std::map<std::string, String> strings;
  std::map<std::string, int> ints;
  void begin(const char *, bool) {}
  void end() {}
  void putBool(const char *key, bool value) { ints[key] = value; }
  void putFloat(const char *, float) {}
  void putInt(const char *key, int value) { ints[key] = value; }
  void putString(const char *key, const String &value) { strings[key] = value; }
} preferences;

struct {
  bool restarted = false;
  void restart() { restarted = true; }
} ESP;

int constrain(int value, int min, int max) { return value < min ? min : value > max ? max : value; }
void saveHistory(bool) {}
bool saveWebUiPassword() { return true; }
void delay(int) {}

const int MAX_BMS = 16;
int g_bms_count, g_force_cell_count, g_soc_source_mode, g_temp_mode, g_can_protocol,
    g_theme_id, g_mqtt_port, g_timezone_offset;
float g_maint_target_v, g_charge_amps, g_discharge_amps, g_cvl_voltage, g_safe_volt,
    g_safe_cell, g_tc_min, g_tc_max, g_td_min, g_td_max, g_safe_drift;
bool g_maint_charge_mode, g_auto_balance_enable, g_easy_mode, g_expert_mode,
    g_setup_done, g_sd_enable, g_sd_spy, g_serial_debug, g_mqtt_enable,
    g_victron_enable, g_mqtt_full, g_ha_enable;
String g_mqtt_server, g_mqtt_user, g_mqtt_pass, g_ntp_server;

#include "save_handler.h"

bool checkSave(const char *scenario, const char *posted, bool clear, const String &expected,
               const char *host = "broker.test", const char *port = "1883") {
  const String existing = "fixture-pass";
  g_mqtt_pass = preferences.strings["mq_pw"] = existing;
  g_mqtt_server = preferences.strings["mq_ip"] = "broker.test";
  g_mqtt_port = preferences.ints["mq_pt"] = 1883;
  g_theme_id = preferences.ints["theme"] = 0;
  server.args = {{"theme", "2"}, {"mq_en", "on"}, {"mq_ip", host},
                 {"mq_pt", port}, {"mq_us", "fixture-user"}, {"mq_pw", posted}};
  if (clear) server.args["mq_pw_clear"] = "on";
  server.status = 0;
  ESP.restarted = false;
  handleSave();
  const String saved = preferences.strings.at("mq_pw");
  const bool ok = saved.bytes() == expected.bytes() && g_mqtt_pass.bytes() == expected.bytes() &&
                  preferences.strings.at("mq_ip").bytes() == host && preferences.ints.at("mq_pt") == std::atoi(port) &&
                  preferences.ints.at("theme") == 2 && preferences.ints.at("mq_en") == 1 &&
                  server.status == 303 && ESP.restarted;
  std::cout << (ok ? "PASS " : "FAIL ") << scenario << ": theme=" << preferences.ints.at("theme")
            << ", MQTT enabled=" << preferences.ints.at("mq_en")
            << ", stored password length " << existing.length() << " -> " << saved.length()
            << " (expected " << expected.length() << ")\n";
  return ok;
}

int main() {
  const bool keep = checkSave("theme-only save", "", false, "fixture-pass");
  const bool replace = checkSave("replace password", "new-fixture-pass", false, "new-fixture-pass");
  const bool clear = checkSave("explicitly clear password", "", true, "");
  const bool hostChange = checkSave("broker host change without password clears it", "", false, "", "other-broker.test");
  const bool portChange = checkSave("broker port change without password clears it", "", false, "", "broker.test", "8883");
  const bool brokerReplace = checkSave("broker change with a new password replaces it", "new-fixture-pass", false,
                                       "new-fixture-pass", "other-broker.test", "8883");
  return !(keep && replace && clear && hostChange && portChange && brokerReplace);
}
