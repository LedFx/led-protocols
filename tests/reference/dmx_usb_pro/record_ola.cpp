// Runs OLA's own code for these boxes against a box on a socket, for record.py.
// From OLA it takes the widgets, the detector, and the parts of the library that they
// need. Stand-ins are below: a serial port, a scheduler, the log, and two functions.

#include <stdint.h>
#include <stdlib.h>
#include <sys/select.h>

#include <deque>
#include <iostream>
#include <map>
#include <string>

#include "ola/Callback.h"
#include "ola/DmxBuffer.h"
#include "ola/Logging.h"
#include "ola/io/Descriptor.h"
#include "ola/io/IOUtils.h"
#include "ola/network/NetworkUtils.h"
#include "ola/thread/SchedulingExecutorInterface.h"
#include "plugins/usbpro/GenericUsbProWidget.h"
#include "plugins/usbpro/UltraDMXProWidget.h"
#include "plugins/usbpro/UsbProWidgetDetector.h"

using ola::DmxBuffer;
using ola::io::ConnectedDescriptor;
using ola::plugin::usbpro::GenericUsbProWidget;
using ola::plugin::usbpro::UltraDMXProWidget;
using ola::plugin::usbpro::UsbProWidgetDetector;
using ola::plugin::usbpro::UsbProWidgetInformation;
using ola::plugin::usbpro::usb_pro_parameters;
using ola::thread::timeout_id;

namespace ola {
log_level logging_level = OLA_LOG_WARN;
LogLine::LogLine(const char *, int, log_level) {}
LogLine::~LogLine() { std::cerr << "OLA: " << m_stream.str(); }

namespace network {
// The computers that record are little-endian.
uint32_t LittleEndianToHost(uint32_t value) { return value; }
}  // namespace network
namespace io {
bool AcquireUUCPLockAndOpen(const std::string &, int, int *) { return false; }
}  // namespace io
}  // namespace ola

// A DMX USB Pro: Enttec's own class adds RDM, which nobody needs here.
class Pro : public GenericUsbProWidget {
 public:
  explicit Pro(ConnectedDescriptor *port) : GenericUsbProWidget(port) {}
  void Stop() { GenericStop(); }
};

class Port : public ConnectedDescriptor {
 public:
  explicit Port(int fd) : m_fd(fd) {}
  ola::io::DescriptorHandle ReadDescriptor() const { return m_fd; }
  ola::io::DescriptorHandle WriteDescriptor() const { return m_fd; }
  bool Close() { return true; }

 protected:
  bool IsSocket() const { return true; }

 private:
  int m_fd;
};

// Runs what is due when the box has been silent for a fifth of a second.
class Scheduler : public ola::thread::SchedulingExecutorInterface {
 public:
  explicit Scheduler(Port *port) : m_port(port), m_last(0) {}

  timeout_id RegisterRepeatingTimeout(unsigned int, ola::Callback0<bool> *) {
    abort();
  }
  timeout_id RegisterRepeatingTimeout(const ola::TimeInterval &,
                                      ola::Callback0<bool> *) {
    abort();
  }
  timeout_id RegisterSingleTimeout(const ola::TimeInterval &,
                                   ola::SingleUseCallback0<void> *) {
    abort();
  }
  timeout_id RegisterSingleTimeout(unsigned int,
                                   ola::SingleUseCallback0<void> *callback) {
    m_timeouts[++m_last] = callback;
    return reinterpret_cast<timeout_id>(m_last);
  }
  void RemoveTimeout(timeout_id id) {
    std::map<uintptr_t, ola::SingleUseCallback0<void> *>::iterator found =
        m_timeouts.find(reinterpret_cast<uintptr_t>(id));
    if (found != m_timeouts.end()) {
      delete found->second;
      m_timeouts.erase(found);
    }
  }
  void Execute(ola::BaseCallback0<void> *callback) {
    m_callbacks.push_back(callback);
  }
  void DrainCallbacks() {
    while (!m_callbacks.empty()) {
      ola::BaseCallback0<void> *callback = m_callbacks.front();
      m_callbacks.pop_front();
      callback->Run();
    }
  }

  // Until nothing arrives and nothing is left to do.
  void Run() {
    while (true) {
      DrainCallbacks();
      fd_set ready;
      FD_ZERO(&ready);
      FD_SET(m_port->ReadDescriptor(), &ready);
      struct timeval wait = {0, 200000};
      if (select(m_port->ReadDescriptor() + 1, &ready, NULL, NULL, &wait) > 0) {
        if (m_port->DataRemaining() == 0)
          return;
        m_port->PerformRead();
      } else if (!m_timeouts.empty()) {
        ola::SingleUseCallback0<void> *callback = m_timeouts.begin()->second;
        m_timeouts.erase(m_timeouts.begin());
        callback->Run();
      } else if (m_callbacks.empty()) {
        return;
      }
    }
  }

 private:
  Port *m_port;
  uintptr_t m_last;
  std::map<uintptr_t, ola::SingleUseCallback0<void> *> m_timeouts;
  std::deque<ola::BaseCallback0<void> *> m_callbacks;
};

// What OLA made of the box, as lines of a name and a value.
void Found(ConnectedDescriptor *, const UsbProWidgetInformation *box) {
  std::cout << "esta_id " << box->esta_id << "\nmanufacturer " << box->manufacturer
            << "\ndevice_id " << box->device_id << "\ndevice " << box->device
            << "\nserial " << box->serial << "\nfirmware "
            << (box->firmware_version >> 8) << "."
            << (box->firmware_version & 0xff) << std::endl;
  delete box;
}

void NotFound(ConnectedDescriptor *) { std::cout << "not_found 1" << std::endl; }

void Parameters(bool status, const usb_pro_parameters &parameters) {
  std::cout << "status " << status << "\nbreak_time "
            << static_cast<int>(parameters.break_time) << "\nmark_after_break "
            << static_cast<int>(parameters.mab_time) << "\nrate "
            << static_cast<int>(parameters.rate) << std::endl;
}

DmxBuffer Levels(unsigned int channels, unsigned int first) {
  DmxBuffer buffer;
  buffer.Blackout();
  std::string levels;
  for (unsigned int i = 0; i < channels; i++)
    levels.push_back(static_cast<char>((first + i * 7) % 256));
  buffer.Set(reinterpret_cast<const uint8_t *>(levels.data()), levels.size());
  return buffer;
}

int main(int argc, char *argv[]) {
  if (argc < 3)
    return 2;
  Port port(atoi(argv[1]));
  Scheduler scheduler(&port);
  const std::string action(argv[2]);
  if (action == "detect") {
    UsbProWidgetDetector detector(&scheduler, ola::NewCallback(&Found),
                                  ola::NewCallback(&NotFound), 200);
    detector.Discover(&port);
    scheduler.Run();
  } else if (action == "parameters") {
    Pro widget(&port);
    if (argc == 6)
      widget.SetParameters(atoi(argv[3]), atoi(argv[4]), atoi(argv[5]));
    widget.GetParameters(ola::NewSingleCallback(&Parameters));
    scheduler.Run();
  } else if (action == "frame" && argc == 5) {
    Pro widget(&port);
    widget.SendDMX(Levels(atoi(argv[3]), atoi(argv[4])));
  } else if (action == "two_frames" && argc == 5) {
    UltraDMXProWidget widget(&port);
    widget.SendDMX(Levels(atoi(argv[3]), atoi(argv[4])));
    widget.SendSecondaryDMX(Levels(atoi(argv[3]), atoi(argv[4]) + 1));
  } else {
    return 2;
  }
  return 0;
}
