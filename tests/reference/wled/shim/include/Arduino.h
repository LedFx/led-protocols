// The few things of Arduino that the original files use.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <deque>
#include <functional>
#include <string>

typedef uint8_t byte;

unsigned long millis();
time_t shimTime();
#define time(x) shimTime()
inline void yield() {}

inline uint32_t swapped(uint32_t v) {
  return (v << 24) | ((v & 0xff00) << 8) | ((v >> 8) & 0xff00) | (v >> 24);
}
inline uint16_t swapped16(uint16_t v) { return uint16_t((v << 8) | (v >> 8)); }
#undef htonl
#undef htons
#define htonl(v) swapped(v)
#define htons(v) swapped16(v)

#define PROGMEM
#define memcmp_P memcmp
#define snprintf_P snprintf
#define highByte(w) uint8_t((w) >> 8)
#define lowByte(w) uint8_t((w) & 0xff)
inline void copyText(char* to, const char* from, size_t size) {
  snprintf(to, size, "%s", from);
}
#undef strlcpy
#define strlcpy copyText

struct String : std::string {
  String() {}
  String(const char* text) : std::string(text) {}
  String& operator+=(const char* text) { append(text); return *this; }
  String& operator+=(char c) { push_back(c); return *this; }
  void trim() {}
};

struct IPAddress {
  uint8_t bytes[4] = {};
  IPAddress() {}
  IPAddress(uint8_t a, uint8_t b, uint8_t c, uint8_t d) : bytes{a, b, c, d} {}
  uint8_t operator[](int i) const { return bytes[i]; }
  uint8_t& operator[](int i) { return bytes[i]; }
  bool operator==(const IPAddress& o) const { return !memcmp(bytes, o.bytes, 4); }
  operator uint32_t() const { uint32_t v; memcpy(&v, bytes, 4); return v; }
};

// The serial line. What the light answers isn't kept.
struct SerialPort {
  std::deque<uint8_t> in;
  explicit operator bool() const { return true; }
  size_t available() const { return in.size(); }
  int peek() const { return in.empty() ? -1 : in.front(); }
  int read() {
    int next = peek();
    if (next >= 0) in.pop_front();
    return next;
  }
  template <typename T> void print(T) {}
  template <typename T> void println(T) {}
  void println() {}
  void write(int) {}
  template <typename... T> void printf_P(T...) {}
  void flush() {}
  void begin(uint32_t) {}
  void setTimeout(int) {}
};
extern SerialPort Serial;
