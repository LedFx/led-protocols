// What LEDstream.pde needs of an Arduino: a serial port that reads standard input, and
// an SPI bus and an LED whose use main.cpp writes down.
#pragma once

#include <cstdint>

struct SerialPort {
  void begin(long) {}
  int read();
  void print(const char*) {}
};
extern SerialPort Serial;

struct SpiBus {
  void begin() {}
  void setBitOrder(int) {}
  void setDataMode(int) {}
  void setClockDivider(int) {}
};
static SpiBus SPI;

// The byte that goes to the LEDs.
struct DataRegister { void operator=(uint8_t level); };
extern DataRegister SPDR;
// The LED on the board, which goes on when a frame is complete.
struct Port {
  void operator|=(int);
  void operator&=(int) {}
};
extern Port PORTB;
static int DDRB;

static const int SPSR = 1, SPIF = 0, PORTB5 = 5;
static const int MSBFIRST = 1, SPI_MODE0 = 0, SPI_CLOCK_DIV16 = 0;
#define _BV(bit) (1 << (bit))

unsigned long millis();
unsigned long micros();
void delay(unsigned long);
