#pragma once

#include <cstdio>
#include <string>

class String {
  std::string value;

 public:
  String() = default;
  String(const char *s) : value(s) {}
  String(int n) : value(std::to_string(n)) {}
  String(unsigned long n) : value(std::to_string(n)) {}
  String(float n, int digits = 2) {
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%.*f", digits, n);
    value = buf;
  }
  int length() const { return value.size(); }
  void reserve(int size) { value.reserve(size); }
  char operator[](int i) const { return value[i]; }
  void operator+=(char c) { value += c; }
  void operator+=(const String &s) { value += s.value; }
  friend String operator+(String a, const String &b) { a += b; return a; }
  void replace(const std::string &from, const std::string &to) {
    size_t pos = 0;
    while ((pos = value.find(from, pos)) != std::string::npos) {
      value.replace(pos, from.size(), to);
      pos += to.size();
    }
  }
  const char *c_str() const { return value.c_str(); }
  const std::string &bytes() const { return value; }
};
