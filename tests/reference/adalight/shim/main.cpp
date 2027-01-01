// Runs the original LEDstream.pde over the bytes of standard input. It writes one line
// for each frame that the sketch completes, with its bytes in hexadecimal digits, and
// "dark" when it turns the LEDs off after a while without data. Then it ends.
#include <cstdio>
#include <cstdlib>
#include <vector>

#include "SPI.h"

static unsigned long now = 0;
static bool ended = false, ready = false;
static std::vector<uint8_t> bytes;

unsigned long micros() { return now += 20; }
unsigned long millis() { return (now += ended ? 10000 : 20) / 1000; }

int SerialPort::read() {
  ready = true;  // the test pattern of the start is over
  int next = ended ? EOF : getchar();
  ended |= next == EOF;
  return next;
}

void DataRegister::operator=(uint8_t level) {
  if (ready) bytes.push_back(level);
}

void Port::operator|=(int) {
  for (uint8_t level : bytes) printf("%02x", level);
  printf("\n");
  bytes.clear();
}

void delay(unsigned long) {
  if (!ready) return;
  printf("dark\n");
  exit(0);
}

SerialPort Serial;
DataRegister SPDR;
Port PORTB;

#include "../original/LEDstream.pde"

int main() { setup(); }
