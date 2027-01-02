// The few functions of libuuid that OLA's CIDImpl uses, so that building the benchmark
// needs no development package. Only the sender's ID goes through them.
#pragma once

#include <cstdio>
#include <cstdlib>
#include <cstring>

typedef unsigned char uuid_t[16];

inline void uuid_clear(uuid_t id) { std::memset(id, 0, 16); }
inline void uuid_copy(uuid_t to, const uuid_t from) { std::memcpy(to, from, 16); }
inline int uuid_compare(const uuid_t a, const uuid_t b) { return std::memcmp(a, b, 16); }
inline int uuid_is_null(const uuid_t id) {
  const uuid_t none = {0};
  return uuid_compare(id, none) == 0;
}
inline void uuid_generate(uuid_t id) {
  for (int i = 0; i < 16; ++i) id[i] = static_cast<unsigned char>(std::rand());
}
inline void uuid_unparse(const uuid_t, char* text) { text[0] = '\0'; }
inline int uuid_parse(const char*, uuid_t) { return -1; }
