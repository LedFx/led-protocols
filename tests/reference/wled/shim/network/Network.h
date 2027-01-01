#pragma once

#include <Arduino.h>

struct NetworkClass {
  IPAddress localIP() const { return IPAddress(127, 0, 0, 1); }
  void localMAC(uint8_t* mac) const { memset(mac, 0, 6); }
};
static NetworkClass Network;
