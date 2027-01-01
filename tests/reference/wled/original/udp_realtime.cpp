// Lines 17 and 461 to 739 of wled00/udp.cpp of WLED 16.1.0, unchanged, without the
// notifier before them and the output after them. WLED is copyright (c) 2016-present
// Christian Schwinne and individual WLED contributors, licensed under the EUPL v. 1.2
// or later (LICENSE).
#include "wled.h"

#define UDP_IN_MAXSIZE 1472      // enough space for 490 RGB LEDs

// realtimeLock() is called from UDP notifications, JSON API or serial Ada
void realtimeLock(uint32_t timeoutMs, byte md)
{
  if (!realtimeMode && !realtimeOverride) {
    if (useMainSegmentOnly) {
      Segment& mainseg = strip.getMainSegment();
      mainseg.clear(); // clear entire segment (in case sender transmits less pixels)
      mainseg.freeze = true;
      // if WLED was off and using main segment only, freeze non-main segments so they stay off
      if (bri == 0) {
        for (size_t s = 0; s < strip.getSegmentsNum(); s++) strip.getSegment(s).freeze = true;
      }
    } else {
      // clear entire strip
      strip.fill(BLACK);
    }
    // if strip is off (bri==0) and not already in RTM
    if (briT == 0) {
      strip.setBrightness(briLast, true);
    }
  }

  if (realtimeTimeout != UINT32_MAX) {
    realtimeTimeout = (timeoutMs == 255001 || timeoutMs == 65000) ? UINT32_MAX : millis() + timeoutMs;
  }
  realtimeMode = md;

  if (realtimeOverride) return;
  if (arlsForceMaxBri) strip.setBrightness(255, true);
  if (briT > 0 && md == REALTIME_MODE_GENERIC) strip.show();
}

void exitRealtime() {
  if (!realtimeMode) return;
  if (realtimeOverride == REALTIME_OVERRIDE_ONCE) realtimeOverride = REALTIME_OVERRIDE_NONE;
  strip.setBrightness(bri, true);
  realtimeTimeout = 0; // cancel realtime mode immediately
  realtimeMode = REALTIME_MODE_INACTIVE; // inform UI immediately
  realtimeIP[0] = 0;
  if (useMainSegmentOnly) { // unfreeze live segment again
    strip.getMainSegment().freeze = false;
    strip.trigger();
  } else {
    strip.show(); // possible fix for #3589
  }
  updateInterfaces(CALL_MODE_WS_SEND);
}


#define TMP2NET_OUT_PORT 65442

static void sendTPM2Ack() {
  notifierUdp.beginPacket(notifierUdp.remoteIP(), TMP2NET_OUT_PORT);
  uint8_t response_ack = 0xac;
  notifierUdp.write(&response_ack, 1);
  notifierUdp.endPacket();
}


void handleNotifications()
{
  IPAddress localIP;

  //send second notification if enabled
  if(udpConnected && (notificationCount < udpNumRetries) && ((millis()-notificationSentTime) > 250)){
    notify(notificationSentCallMode,true);
  }

  // show new realtime data at most every 16 ms: without PUSH a frame may still be missing packets or universes.
  // A DDP frame that ended with PUSH is complete, so it follows the "Target refresh rate" setting instead
  // (unlimited = MIN_FRAME_DELAY), but never waits longer than 16 ms
  const uint32_t realtimeFrameTime = e131NewDataPushed ? std::min<uint32_t>(strip.getFrameTime(), 16U) : 16U;
  if (e131NewData && millis() - strip.getLastShow() >= realtimeFrameTime)
  {
    e131NewData = false;
    if (useMainSegmentOnly) strip.trigger();
    else                    strip.show();
  }

  //unlock strip when realtime UDP times out
  if (realtimeMode && millis() > realtimeTimeout) exitRealtime();

  //receive UDP notifications
  if (!udpConnected) return;

  bool isSupp = false;
  size_t packetSize = notifierUdp.parsePacket();
  if (!packetSize && udp2Connected) {
    packetSize = notifier2Udp.parsePacket();
    isSupp = true;
  }

  uint8_t udpIn[UDP_IN_MAXSIZE +1];   // receive buffer shared by all UDP handlers below (+1 for string terminator)

  //hyperion / raw RGB
  if (!packetSize && udpRgbConnected) {
    packetSize = udpParse(rgbUdp, UDP_IN_MAXSIZE); // discards oversized messages
    if (packetSize > 0) {
      if (!receiveDirect) { udpDropRXBuffer(rgbUdp); return; }
      if (packetSize < 3) { udpDropRXBuffer(rgbUdp); return; } // packetSize must be at least 3 bytes
      realtimeIP = rgbUdp.remoteIP();
      DEBUG_PRINTLN(rgbUdp.remoteIP());

      int rgblen = rgbUdp.read(udpIn, packetSize);
      udpDropRXBuffer(rgbUdp);              // drop remaining bytes (better safe than sorry)
      if (rgblen < int(packetSize)) return; // quit on read error
      realtimeLock(realtimeTimeoutMs, REALTIME_MODE_HYPERION);
      if (realtimeOverride) return;
      unsigned totalLen = strip.getLengthTotal();
      for (size_t i = 0, id = 0; i < packetSize -2 && id < totalLen; i += 3, id++) {
        setRealtimePixel(id, udpIn[i], udpIn[i+1], udpIn[i+2], 0);
      }
      if (useMainSegmentOnly) strip.trigger();
      else                    strip.show();
      return;
    }
  }

  localIP = Network.localIP();
  //notifier and UDP realtime
  if (packetSize < 1) return; // no data received
  if (!isSupp && notifierUdp.remoteIP() == localIP) { udpDropRXBuffer(notifierUdp); return; } //don't process broadcasts we send ourselves

  bool tooLarge = packetSize > UDP_IN_MAXSIZE;
  packetSize = min(packetSize, size_t(UDP_IN_MAXSIZE));   // only read what fits into the receive buffer

  memset(udpIn, 0, packetSize +1);       // clear buffer
  int len;
  if (isSupp) len = notifier2Udp.read(udpIn, packetSize);
  else        len =  notifierUdp.read(udpIn, packetSize);
  udpDropRXBuffer(isSupp ? notifier2Udp: notifierUdp); // drop remaining bytes (if any)
  if (len < int(packetSize)) return; // quit on read error
  if (tooLarge && (udpIn[0] == '{' || (udpIn[0] >= 'A' && udpIn[0] <= 'Z'))) return; //reject oversized HTTP API or JSON API requests

  // WLED nodes info notifications
  if (isSupp && len >= 40 && udpIn[0] == 255 && udpIn[1] == 1) {
    if (!nodeListEnabled || notifier2Udp.remoteIP() == localIP) return;

    unsigned unit = udpIn[39];
    NodesMap::iterator it = Nodes.find(unit);
    if (it == Nodes.end() && Nodes.size() < WLED_MAX_NODES) { // Create a new element when not present
      Nodes[unit].age = 0;
      it = Nodes.find(unit);
    }

    if (it != Nodes.end()) {
      for (size_t x = 0; x < 4; x++) {
        it->second.ip[x] = udpIn[x + 2];
      }
      it->second.age = 0; // reset 'age counter'
      char tmpNodeName[33] = { 0 };
      memcpy(&tmpNodeName[0], reinterpret_cast<byte *>(&udpIn[6]), 32);
      tmpNodeName[32]     = 0;
      it->second.nodeName = tmpNodeName;
      it->second.nodeName.trim();
      it->second.nodeType = udpIn[38];
      uint32_t build = 0;
      if (len >= 44)
        for (size_t i=0; i<sizeof(uint32_t); i++)
          build |= udpIn[40+i]<<(8*i);
      it->second.build = build;
    }
    return;
  }

  //wled notifier, ignore if realtime packets active
  if (udpIn[0] == 0 && !realtimeMode && receiveGroups)
  {
    DEBUG_PRINTF_P("UDP notification from: %d.%d.%d.%d, %d bytes.\n", notifierUdp.remoteIP()[0], notifierUdp.remoteIP()[1], notifierUdp.remoteIP()[2], notifierUdp.remoteIP()[3], len);
    (void) parseNotifyPacket(udpIn, len);
  }
  if (udpIn[0] == 0) return; // don't pass notify "type 0" packets to other handlers

  if (receiveDirect) {
    //TPM2.NET
    if (udpIn[0] == 0x9c) {
      //WARNING: this code assumes that the final TMP2.NET payload is evenly distributed if using multiple packets (ie. frame size is constant)
      //if the number of LEDs in your installation doesn't allow that, please include padding bytes at the end of the last packet
      byte tpmType = udpIn[1];
      if (tpmType == 0xaa) { //TPM2.NET polling, expect answer
        sendTPM2Ack(); return;
      }
      if (tpmType != 0xda) return; // return if notTPM2.NET data
      if (packetSize < 6) return;  // prevent reading past end of buffer

      realtimeIP = (isSupp) ? notifier2Udp.remoteIP() : notifierUdp.remoteIP();
      realtimeLock(realtimeTimeoutMs, REALTIME_MODE_TPM2NET);
      if (realtimeOverride) return;

      tpmPacketCount++; //increment the packet count
      if (tpmPacketCount == 1) tpmPayloadFrameSize = (udpIn[2] << 8) + udpIn[3]; //save frame size for the whole payload if this is the first packet
      byte packetNum = udpIn[4]; //starts with 1!
      byte numPackets = udpIn[5];

      unsigned id = (tpmPayloadFrameSize/3)*(packetNum-1); //start LED
      unsigned totalLen = strip.getLengthTotal();
      // Clamp to prevent buffer overread: loop accesses up to udpIn[tpmPayloadFrameSize + 5]
      size_t currentPayloadFrameSize = (packetSize >= 6) ? min(tpmPayloadFrameSize, uint16_t(packetSize - 6)) : 0;
      for (size_t i = 6; i < currentPayloadFrameSize + 4U && id < totalLen; i += 3, id++) {
        setRealtimePixel(id, udpIn[i], udpIn[i+1], udpIn[i+2], 0);
      }
      if (tpmPacketCount == numPackets) { //reset packet count and show if all packets were received
        tpmPacketCount = 0;
        if (useMainSegmentOnly) strip.trigger();
        else                    strip.show();
      }
      return;
    }

    //UDP realtime: 1 warls 2 drgb 3 drgbw 4 dnrgb 5 dnrgbw
    if (udpIn[0] > 0 && udpIn[0] < 6) {
      realtimeIP = (isSupp) ? notifier2Udp.remoteIP() : notifierUdp.remoteIP();
      DEBUG_PRINTLN(realtimeIP);
      if (packetSize < 2) return;

      if (udpIn[1] == 0) {
        realtimeTimeout = 0; // cancel realtime mode immediately
        return;
      } else {
        realtimeLock(udpIn[1]*1000 +1, REALTIME_MODE_UDP);
      }
      if (realtimeOverride) return;

      unsigned totalLen = strip.getLengthTotal();
      if (udpIn[0] == 1 && packetSize > 5) { //warls
        for (size_t i = 2; i < packetSize -3; i += 4) {
          setRealtimePixel(udpIn[i], udpIn[i+1], udpIn[i+2], udpIn[i+3], 0);
        }
      } else if (udpIn[0] == 2 && packetSize > 4) { //drgb
        for (size_t i = 2, id = 0; i < packetSize -2 && id < totalLen; i += 3, id++)
          {
            setRealtimePixel(id, udpIn[i], udpIn[i+1], udpIn[i+2], 0);
          }
      } else if (udpIn[0] == 3 && packetSize > 5) { //drgbw
          for (size_t i = 2, id = 0; i < packetSize -3 && id < totalLen; i += 4, id++) {
            setRealtimePixel(id, udpIn[i], udpIn[i+1], udpIn[i+2], udpIn[i+3]);
          }
      } else if (udpIn[0] == 4 && packetSize > 6) { //dnrgb
        unsigned id = ((udpIn[3] << 0) & 0xFF) + ((udpIn[2] << 8) & 0xFF00);
        for (size_t i = 4; i < packetSize -2 && id < totalLen; i += 3, id++) {
          setRealtimePixel(id, udpIn[i], udpIn[i+1], udpIn[i+2], 0);
        }
      } else if (udpIn[0] == 5 && packetSize > 7) { //dnrgbw
        unsigned id = ((udpIn[3] << 0) & 0xFF) + ((udpIn[2] << 8) & 0xFF00);
        for (size_t i = 4; i < packetSize -2 && id < totalLen; i += 4, id++) {
          setRealtimePixel(id, udpIn[i], udpIn[i+1], udpIn[i+2], udpIn[i+3]);
        }
      }
      if (useMainSegmentOnly) strip.trigger();
      else                    strip.show();
      return;
    }
  }

  // API over UDP
  udpIn[packetSize] = '\0';

  if (requestJSONBufferLock(JSON_LOCK_NOTIFY)) {
    if (udpIn[0] >= 'A' && udpIn[0] <= 'Z') { //HTTP API
      String apireq = "win"; apireq += '&'; // reduce flash string usage
      apireq += (char*)udpIn;
      handleSet(nullptr, apireq);
    } else if (udpIn[0] == '{') { //JSON API
      DeserializationError error = deserializeJson(*pDoc, udpIn);
      JsonObject root = pDoc->as<JsonObject>();
      if (!error && !root.isNull()) deserializeState(root);
    }
    releaseJSONBufferLock();
  }

  UsermodManager::onUdpPacket(udpIn, packetSize);
}


void setRealtimePixel(uint16_t i, byte r, byte g, byte b, byte w)
{
  unsigned pix = i + arlsOffset;
  strip.setRealtimePixelColor(pix, RGBW32(r,g,b,w));
}
