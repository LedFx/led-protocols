// What a native sender gives to the benchmark: benchmark/native.py calls it with ctypes.
//
// A frame is the red, green and blue of each LED, 170 LEDs to a universe. The time is
// taken here, so that the way from Python into this code is not part of it.
#pragma once

#include <cstddef>
#include <cstdint>
#include <ctime>

constexpr size_t kChannels = 510;
constexpr size_t kSlots = 512;

inline double now() {
  timespec time;
  clock_gettime(CLOCK_MONOTONIC, &time);
  return static_cast<double>(time.tv_sec) + static_cast<double>(time.tv_nsec) * 1e-9;
}

// With `discard` a sender makes the packets and throws them away. In `failed` it counts
// the frames that it could not send.
template <typename Sender>
double time_frames(Sender* sender, bool discard, const uint8_t* even, const uint8_t* odd,
                   size_t channels, long loops) {
  sender->discard = discard;
  const double begin = now();
  for (long loop = 0; loop < loops; ++loop) {
    sender->frame(loop % 2 ? odd : even, channels);
  }
  return now() - begin;
}

#define BENCHMARK_SENDER(name, Sender)                                                   \
  extern "C" void* name##_open(const char* host, int port) {                             \
    return new Sender(host, port);                                                       \
  }                                                                                      \
  extern "C" void name##_close(void* sender) { delete static_cast<Sender*>(sender); }    \
  extern "C" long name##_failed(void* sender) {                                          \
    return static_cast<Sender*>(sender)->failed;                                         \
  }                                                                                      \
  extern "C" double name##_time(void* sender, bool discard, const uint8_t* even,         \
                                const uint8_t* odd, size_t channels, long loops) {       \
    return time_frames(static_cast<Sender*>(sender), discard, even, odd, channels,       \
                       loops);                                                           \
  }
