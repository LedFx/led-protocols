// What the firmware takes from the Arduino core, as far as its protocol needs it. The
// time stands still and no task starts, so loop() does the work, as it does on an
// ESP32 without tasks and on every ESP8266.
#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

using std::min;
typedef uint8_t byte;
typedef const char* PGM_VOID_P;
#define pgm_read_byte(address) (*reinterpret_cast<const uint8_t*>(address))
#define pgm_read_word(address) (*reinterpret_cast<const uint16_t*>(address))
#define pgm_read_dword(address) (*reinterpret_cast<const uint32_t*>(address))

inline unsigned long millis() { return 0; }
inline void delay(unsigned long) {}
inline void yield() {}

struct
{
	std::string incoming;
	std::string said;

	void setRxBufferSize(int) {}
	void setTimeout(int) {}
	void begin(int) {}
	void flush() {}
	operator bool() { return true; }

	int available() { return incoming.size(); }
	size_t read(uint8_t* target, size_t size)
	{
		size = min(size, incoming.size());
		memcpy(target, incoming.data(), size);
		incoming.erase(0, size);
		return size;
	}
	void write(const char* text) { said += text; }
	void print(const char* text) { said += text; }
	void print(long number) { said += std::to_string(number); }
	void println(const char* text) { said += std::string(text) + "\r\n"; }
	void println(long number) { println(std::to_string(number).c_str()); }
} Serial;

struct
{
	int getFreeHeap() { return 0; }
} ESP;

typedef void* TaskHandle_t;
typedef void* xSemaphoreHandle;
#define portMAX_DELAY 0
inline xSemaphoreHandle xSemaphoreCreateBinary() { return nullptr; }
inline void xSemaphoreTake(xSemaphoreHandle, int) {}
inline void xSemaphoreGive(xSemaphoreHandle) {}
inline int uxTaskGetStackHighWaterMark(TaskHandle_t) { return 0; }
inline void xTaskCreatePinnedToCore(void (*)(void*), const char*, int, void*, int, TaskHandle_t*, int) {}
