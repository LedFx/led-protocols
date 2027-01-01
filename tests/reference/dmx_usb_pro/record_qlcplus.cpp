// Runs the code of QLC+ for these boxes against a box on a socket, for record.py.
// Only the serial port is a stand-in: everything else is the plugin as it is, with Qt.

#include <poll.h>
#include <stdlib.h>
#include <sys/socket.h>

#include <QCoreApplication>
#include <iostream>
#include <string>

#include "dmxinterface.h"
#include "enttecdmxusbpro.h"
#include "euroliteusbdmxpro.h"

class Port : public DMXInterface {
 public:
  Port(int fd, const QString &name)
      : DMXInterface("port", name, "maker", FTDIVID, FTDIPID), m_fd(fd) {}
  Type type() const override { return QtSerial; }
  QString typeString() const override { return "socket"; }
  bool open() override { return m_open = true; }
  bool openByPID(const int) override { return false; }
  bool close() override {
    m_open = false;
    return true;
  }
  bool isOpen() const override { return m_open; }
  bool reset() override { return true; }
  bool setLineProperties() override { return true; }
  bool setBaudRate() override { return true; }
  bool setFlowControl() override { return true; }
  bool setLowLatency(bool) override { return true; }
  bool clearRts() override { return true; }
  bool purgeBuffers() override { return true; }
  bool setBreak(bool) override { return true; }
  bool write(const QByteArray &data) override {
    return send(m_fd, data.constData(), data.size(), 0) == data.size();
  }
  QByteArray read(int size) override {
    struct pollfd ready = {m_fd, POLLIN, 0};
    QByteArray data;
    if (poll(&ready, 1, 200) > 0) {
      data.resize(size);
      data.resize(qMax(ssize_t(0), recv(m_fd, data.data(), size, 0)));
    }
    return data;
  }
  uchar readByte(bool *ok) override {
    const QByteArray data = read(1);
    if (ok)
      *ok = data.size() == 1;
    return data.isEmpty() ? 0 : uchar(data[0]);
  }

 private:
  int m_fd;
  bool m_open = false;
};

QByteArray levels(int channels, int first) {
  QByteArray data;
  for (int i = 0; i < channels; i++)
    data.append(char((first + i * 7) % 256));
  return data;
}

// Its thread sends by itself, so the recorder keeps one of each message.
void show(DMXUSBWidget *widget, int outputs, int channels, int first) {
  for (int i = 0; i < outputs; i++)
    widget->open(i);
  while (!widget->isOpen())
    QThread::msleep(1);
  for (int i = 0; i < outputs; i++)
    widget->writeUniverse(i, i, levels(channels, first + i), true);
  QThread::msleep(150);
  for (int i = 0; i < outputs; i++)
    widget->close(i);
}

int main(int argc, char *argv[]) {
  QCoreApplication application(argc, argv);
  if (argc < 3)
    return 2;
  const int fd = atoi(argv[1]);
  const std::string action(argv[2]);
  const int channels = argc > 3 ? atoi(argv[3]) : 0;
  const int first = argc > 4 ? atoi(argv[4]) : 0;
  if (action == "detect") {
    int esta_id = 0, device_id = 0;
    QString manufacturer, device;
    QByteArray ports;
    Port port(fd, "DMX USB PRO");
    const bool king = EnttecDMXUSBPro::detectDMXKingDevice(
        &port, manufacturer, device, esta_id, device_id, ports);
    std::cout << "dmxking " << king << "\nesta_id " << esta_id << "\nmanufacturer "
              << manufacturer.toStdString() << "\ndevice_id " << device_id
              << "\ndevice " << device.toStdString() << std::endl;
  } else if (action == "frame") {
    EnttecDMXUSBPro widget(new Port(fd, "DMX USB PRO"), 0);
    std::cout << "name " << widget.uniqueName(0, false).toStdString() << std::endl;
    show(&widget, 1, channels, first);
  } else if (action == "two_frames") {
    // As DMXUSBWidget::widgets() sets up an ultraDMX Pro.
    EnttecDMXUSBPro widget(new Port(fd, "ULTRADMX PRO"), 0);
    widget.setPortsMapping({DMXUSBWidget::DMX | DMXUSBWidget::Output | DMXUSBWidget::Input,
                            DMXUSBWidget::DMX | DMXUSBWidget::Output});
    widget.setDMXKingMode();
    show(&widget, 2, channels, first);
  } else if (action == "eurolite") {
    EuroliteUSBDMXPro widget(new Port(fd, "EUROLITE USB DMX512 PRO"), 0);
    show(&widget, 1, channels, first);
  } else {
    return 2;
  }
  return 0;
}
