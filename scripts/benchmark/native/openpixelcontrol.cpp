// The C client of openpixelcontrol. It writes the frame to a TCP connection as it is, so
// there is no packet to make without sending it.
#include <cstdio>
#include <string>

#include "harness.h"

extern "C" {
#include "opc.h"
}

namespace {

class Opc {
 public:
  Opc(const char* host, int port) {
    std::string address = std::string(host) + ":" + std::to_string(port);
    sink_ = opc_new_sink(address.data());
  }

  bool discard = false;
  long failed = 0;

  void frame(const uint8_t* levels, size_t channels) {
    auto* pixels = reinterpret_cast<pixel*>(const_cast<uint8_t*>(levels));
    // Its socket doesn't block. When the other end is slower, it drops the rest of the
    // frame, closes the connection and opens another one.
    failed += !opc_put_pixels(sink_, 0, static_cast<u16>(channels / 3), pixels);
  }

 private:
  opc_sink sink_;
};

}  // namespace

BENCHMARK_SENDER(opc, Opc)
