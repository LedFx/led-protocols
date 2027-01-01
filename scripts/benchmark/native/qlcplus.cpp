// The two packetizers of QLC+, called as its E131Controller::sendDmx() and
// ArtNetController::sendDmx() do in their default mode: every universe has 512 slots,
// and every packet goes out through a QUdpSocket.
#include <QCoreApplication>
#include <QHostAddress>
#include <QUdpSocket>

#include "artnetpacketizer.h"
#include "e131packetizer.h"
#include "harness.h"

namespace {

// Qt wants one before it opens a socket.
void application() {
  static int count = 1;
  static char name[] = "benchmark";
  static char* arguments[] = {name, nullptr};
  static QCoreApplication instance(count, arguments);
}

class Output {
 public:
  Output(const char* host, int port) : address_(host), port_(static_cast<quint16>(port)) {
    application();
  }

  bool discard = true;
  long failed = 0;

 protected:
  void packet(const QByteArray& data) {
    if (!discard) {
      const auto sent = socket_.writeDatagram(data.data(), data.size(), address_, port_);
      failed += sent != data.size();
    }
  }

 private:
  QUdpSocket socket_;
  QHostAddress address_;
  quint16 port_;
};

class Sacn : public Output {
 public:
  using Output::Output;

  void frame(const uint8_t* levels, size_t channels) {
    for (size_t first = 0; first < channels; first += kChannels) {
      const QByteArray data(reinterpret_cast<const char*>(levels + first),
                            static_cast<qsizetype>(qMin(kChannels, channels - first)));
      QByteArray packet_data;
      QByteArray universe(kSlots, 0);
      universe.replace(0, data.length(), data);
      packetizer_.setupE131Dmx(packet_data, static_cast<int>(first / kChannels) + 1,
                               E131_PRIORITY_DEFAULT, universe);
      packet(packet_data);
    }
  }

 private:
  E131Packetizer packetizer_{QString("11:22:33:44:55:66")};
};

class ArtNet : public Output {
 public:
  using Output::Output;

  void frame(const uint8_t* levels, size_t channels) {
    for (size_t first = 0; first < channels; first += kChannels) {
      const QByteArray data(reinterpret_cast<const char*>(levels + first),
                            static_cast<qsizetype>(qMin(kChannels, channels - first)));
      const int number = static_cast<int>(first / kChannels);
      QByteArray packet_data;
      QByteArray& universe = universes_[number];
      if (universe.size() == 0) {
        universe.fill(0, kSlots);
      }
      universe.replace(0, data.length(), data);
      packetizer_.setupArtNetDmx(packet_data, number, universe);
      packet(packet_data);
    }
  }

 private:
  ArtNetPacketizer packetizer_;
  QMap<int, QByteArray> universes_;
};

}  // namespace

BENCHMARK_SENDER(sacn, Sacn)
BENCHMARK_SENDER(artnet, ArtNet)
