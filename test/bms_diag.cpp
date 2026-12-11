#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

class String {
  std::string value;

 public:
  String(const char *s = "") : value(s) {}
  String(const std::string &s) : value(s) {}
  String(int n) : value(std::to_string(n)) {}
  String(float n, int digits) {
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%.*f", digits, n);
    value = buf;
  }
  int length() const { return value.size(); }
  void reserve(size_t size) { value.reserve(size); }
  char operator[](int i) const { return value[i]; }
  void operator+=(char c) { value += c; }
  void operator+=(const String &s) { value += s.value; }
  friend String operator+(String a, const String &b) { a += b; return a; }
  String substring(size_t start, size_t end = std::string::npos) const {
    return value.substr(start, end - start);
  }
  void trim() {
    value.erase(value.find_last_not_of(' ') + 1);
    value.erase(0, value.find_first_not_of(' '));
  }
  int toInt() const { return std::atoi(value.c_str()); }
  float toFloat() const { return std::atof(value.c_str()); }
  const std::string &bytes() const { return value; }
};

#include "bms_diag_types.h"

const int g_bms_count = 1, g_soc_source_mode = 0;
unsigned long millis() { return 1; }

struct {
  bool hasArg(const char *key) const { return std::strcmp(key, "id") == 0; }
  String arg(const char *) const { return "0"; }
  void send(int code, const char *type, const String &body) {
    std::cout << code << '\n' << type << '\n' << body.bytes() << '\n';
  }
} server;

struct DiagnosticReply {
  uint8_t command;
  std::vector<uint8_t> data;
};

const DiagnosticReply replies[] = {
  {0x51, {'T','e','s','t',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',' ',
          'V','1',' ',' ','I','D'}},
  {0x4D, {0x07, 0xEA, 12, 11, 10, 9, 8}},
  {0x44, {0, 1, 0, 3, 0, 0, 0, 0, 0, 1, 0}},
  {0x47, {0x0E, 0x10, 0x0A, 0xF0, 0x09, 0xC4, 0x0C, 0x9F, 0x0A, 0xAB, 0x27, 0x10,
          0x16, 0x80, 0x11, 0x80, 0x0F, 0xA0, 0x0C, 0x9F, 0x09, 0xE3, 0x27, 0x10}},
  {0x4B, {0, 0, 0x07, 0xEA, 12, 11, 10, 9, 8, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}},
  {0x42, {0, 1, 0x0C, 0x80, 0, 0, 0, 0x13, 0x88, 0x1F, 0x40, 0, 0x27, 0x10, 0, 0}},
};
unsigned int request_count, reply_mask;
bool invalid_system;

bool tbRequestFrame(uint8_t id, uint8_t command, const uint8_t *, size_t,
                    TBFrame &frame, String &err, bool) {
  const auto index = request_count++;
  assert(id == 0 && index < sizeof(replies) / sizeof(replies[0]) && command == replies[index].command);
  if (!(reply_mask & (1U << index))) {
    err = "No response";
    return false;
  }
  const auto &data = replies[index].data;
  frame = {};
  frame.valid = true;
  frame.info_len = data.size();
  std::copy(data.begin(), data.end(), frame.info);
  if (invalid_system && command == 0x47) frame.info[0] = 0;
  return true;
}

#include "bms_diag_paths.h"

int main(int argc, char **argv) {
  assert(argc == 2 || argc == 3);
  reply_mask = std::strtoul(argv[1], nullptr, 0);
  invalid_system = argc == 3;
  handleServiceBmsDiag();
  assert(request_count == sizeof(replies) / sizeof(replies[0]));
}
