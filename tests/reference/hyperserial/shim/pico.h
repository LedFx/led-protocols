// What the Pico's firmware takes from its SDK, FreeRTOS and TinyUSB, as far as its
// protocol needs it. The DMA channel keeps the bytes that the LEDs get.
#pragma once

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

typedef unsigned int uint;

inline std::string shownBytes;
inline int shownFrames = 0;
inline std::string said;

// FreeRTOS, TinyUSB and the second core: the time stands still and no task starts.
typedef void* TaskHandle_t;
#define configMINIMAL_STACK_SIZE 0
#define configMAX_PRIORITIES 1
inline unsigned long xTaskGetTickCount() { return 0; }
inline int uxTaskGetStackHighWaterMark(TaskHandle_t) { return 0; }
inline size_t xPortGetFreeHeapSize() { return 0; }
inline void xTaskCreate(void (*)(void*), const char*, int, void*, int, TaskHandle_t*) {}
inline void vTaskStartScheduler() {}
inline void panic_unsupported() {}
inline void tusb_init() {}
inline void tud_task() {}
inline bool tud_cdc_connected() { return false; }
inline int tud_cdc_available() { return 0; }
inline uint32_t tud_cdc_read(void*, uint32_t) { return 0; }
inline void tud_cdc_write_str(const char* text) { said += text; }
inline void tud_cdc_write_flush() {}
inline void multicore_launch_core1(void (*)()) {}
inline uint32_t multicore_fifo_pop_blocking() { return 0; }
inline void multicore_fifo_push_blocking(uint32_t) {}

inline uint64_t time_us_64() { return 0; }
inline void busy_wait_us(uint64_t) {}

// The PIO sends each word from its highest bit, and as many bits as the threshold says.
struct pio_hw { uint32_t txf[4]; };
typedef pio_hw* PIO;
inline pio_hw pio0_hw, pio1_hw;
#define pio0 (&pio0_hw)
#define pio1 (&pio1_hw)
struct pio_program_t {};
struct pio_sm_config {};
inline uint pioBits = 0;
inline const pio_program_t neopixel_program, neopixel_parallel_program;
inline const pio_program_t neopixel_ws2812b_program, neopixel_ws2812b_parallel_program;
inline pio_sm_config neopixel_program_get_default_config(uint) { return {}; }
inline pio_sm_config neopixel_parallel_program_get_default_config(uint) { return {}; }
inline pio_sm_config neopixel_ws2812b_program_get_default_config(uint) { return {}; }
inline pio_sm_config neopixel_ws2812b_parallel_program_get_default_config(uint) { return {}; }
inline int pio_claim_unused_sm(PIO, bool) { return 0; }
inline uint pio_add_program(PIO, const pio_program_t*) { return 0; }
inline void pio_remove_program(PIO, const pio_program_t*, uint) {}
inline void pio_gpio_init(PIO, uint) {}
inline uint pio_get_dreq(PIO, uint, bool) { return 0; }
inline void pio_sm_set_consecutive_pindirs(PIO, uint, uint, uint, bool) {}
inline void pio_sm_init(PIO, uint, uint, const pio_sm_config*) {}
inline void pio_sm_set_enabled(PIO, uint, bool) {}
inline void pio_sm_clear_fifos(PIO, uint) {}
inline void pio_sm_unclaim(PIO, uint) {}
#define PIO_FIFO_JOIN_TX 0
inline void sm_config_set_out_pins(pio_sm_config*, uint, uint) {}
inline void sm_config_set_sideset_pins(pio_sm_config*, uint) {}
inline void sm_config_set_out_shift(pio_sm_config*, bool right, bool, uint threshold)
{
	if (right)
		abort();
	pioBits = threshold;
}
inline void sm_config_set_fifo_join(pio_sm_config*, int) {}
inline void sm_config_set_clkdiv(pio_sm_config*, float) {}
#define clk_sys 0
inline uint32_t clock_get_hz(int) { return 125000000; }

// SPI sends the bytes as they lie in memory.
struct spi_inst_t {};
struct spi_hw_t { uint32_t dr; };
inline spi_inst_t spi0_inst;
inline spi_hw_t spi0_hw;
#define spi0 (&spi0_inst)
#define GPIO_FUNC_SPI 1
#define bi_decl(...)
inline spi_hw_t* spi_get_hw(spi_inst_t*) { return &spi0_hw; }
inline uint spi_get_dreq(spi_inst_t*, bool) { return 0; }
inline void spi_init(spi_inst_t*, uint) {}
inline void gpio_set_function(uint, int) {}

// The DMA copies at once.
struct dma_hw_t { uint32_t ints0; };
inline dma_hw_t dmaRegisters;
#define dma_hw (&dmaRegisters)
struct dma_channel_config {};
enum { DMA_SIZE_8 = 1, DMA_SIZE_32 = 4 };
#define DMA_IRQ_0 0
#define PICO_SHARED_IRQ_HANDLER_DEFAULT_ORDER_PRIORITY 0
inline uint dmaUnit = 0, dmaCount = 0;
inline void (*dmaFinished)() = nullptr;
inline uint dma_claim_unused_channel(bool) { return 0; }
inline void dma_channel_unclaim(uint) {}
inline void dma_channel_abort(uint) {}
inline void dma_channel_set_irq0_enabled(uint, bool) {}
inline void irq_add_shared_handler(uint, void (*handler)(), int) { dmaFinished = handler; }
inline void irq_remove_handler(uint, void (*)()) {}
inline void irq_set_enabled(uint, bool) {}
inline dma_channel_config dma_channel_get_default_config(uint) { return {}; }
inline void channel_config_set_dreq(dma_channel_config*, uint) {}
inline void channel_config_set_read_increment(dma_channel_config*, bool) {}
inline void channel_config_set_transfer_data_size(dma_channel_config*, uint unit) { dmaUnit = unit; }
inline void dma_channel_configure(uint, dma_channel_config*, volatile void*, const void*, uint count, bool)
{
	dmaCount = count;
}
inline void dma_channel_set_read_addr(uint channel, const uint8_t* source, bool)
{
	shownBytes.clear();
	if (dmaUnit == DMA_SIZE_8)
		shownBytes.assign(reinterpret_cast<const char*>(source), dmaCount);
	else
		for (uint i = 0; i < dmaCount; i++)
		{
			uint32_t word;
			memcpy(&word, source + i * 4, 4);
			for (uint bit = 0; bit < pioBits; bit += 8)
				shownBytes += char(word >> (24 - bit));
		}
	shownFrames++;
	dma_hw->ints0 = 1u << channel;
	dmaFinished();
}
