// A socket whose packets main.cpp hands over.
#pragma once

#include <Arduino.h>

#include <map>

struct AsyncUDPPacket {
  uint8_t* bytes;
  size_t size;
  uint16_t port;
  uint8_t* data() { return bytes; }
  size_t length() const { return size; }
  uint16_t localPort() const { return port; }
  IPAddress remoteIP() const { return IPAddress(127, 0, 0, 2); }
};

typedef std::function<void(AsyncUDPPacket&)> PacketHandler;
extern std::map<uint16_t, PacketHandler> asyncSockets;

struct AsyncUDP {
  uint16_t port = 0;
  bool listen(uint16_t p) { port = p; return true; }
  bool listenMulticast(IPAddress, uint16_t p) { return listen(p); }
  void onPacket(PacketHandler handler) { asyncSockets[port] = handler; }
};
