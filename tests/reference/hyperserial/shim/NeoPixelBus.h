// A strip in place of the one NeoPixelBus drives: it keeps the bytes that the LEDs get.
// The recording takes the color orders from NeoPixelBus itself, which is under the
// LGPL and isn't copied here. Without it these four do the same.
#pragma once

#include "Arduino.h"

#if __has_include("internal/NeoColorFeatures.h")
#include "internal/NeoSettings.h"
#include "internal/RgbColor.h"
#include "internal/Rgb16Color.h"
#include "internal/Rgb48Color.h"
#include "internal/RgbwColor.h"
#include "internal/Rgbw64Color.h"
#include "internal/NeoColorFeatures.h"
#include "internal/DotStarColorFeatures.h"
#else
struct RgbColor
{
	uint8_t R, G, B;
};

struct RgbwColor
{
	uint8_t R, G, B, W;
};

struct NeoGrbFeature
{
	typedef RgbColor ColorObject;
	static const size_t PixelSize = 3;
	static void applyPixelColor(uint8_t* pixels, uint16_t index, ColorObject color)
	{
		const uint8_t led[] = {color.G, color.R, color.B};
		memcpy(pixels + index * PixelSize, led, PixelSize);
	}
};

struct NeoRbgFeature
{
	typedef RgbColor ColorObject;
	static const size_t PixelSize = 3;
	static void applyPixelColor(uint8_t* pixels, uint16_t index, ColorObject color)
	{
		const uint8_t led[] = {color.R, color.B, color.G};
		memcpy(pixels + index * PixelSize, led, PixelSize);
	}
};

struct NeoGrbwFeature
{
	typedef RgbwColor ColorObject;
	static const size_t PixelSize = 4;
	static void applyPixelColor(uint8_t* pixels, uint16_t index, ColorObject color)
	{
		const uint8_t led[] = {color.G, color.R, color.B, color.W};
		memcpy(pixels + index * PixelSize, led, PixelSize);
	}
};

struct DotStarLbgrFeature
{
	typedef RgbwColor ColorObject;
	static const size_t PixelSize = 4;
	static void applyPixelColor(uint8_t* pixels, uint16_t index, ColorObject color)
	{
		const uint8_t led[] = {uint8_t(0xE0 | min<int>(color.W, 31)), color.B, color.G, color.R};
		memcpy(pixels + index * PixelSize, led, PixelSize);
	}
};
#endif

inline std::string shownBytes;
inline int shownFrames = 0;

struct AnyMethod {};
typedef AnyMethod NeoEsp32I2s1Sk6812Method, NeoEsp32I2s1Ws2812xMethod, DotStarEsp32DmaHspiMethod;
typedef AnyMethod NeoEsp8266Uart1Sk6812Method, NeoEsp8266Uart1Ws2812xMethod, DotStarSpiMethod;
typedef AnyMethod NeoWs2801Spi2MhzMethod;

template <class Feature, class Method>
class NeoPixelBus
{
	std::string pixels;

public:
	NeoPixelBus(uint16_t count, int = 0) : pixels(count * Feature::PixelSize, '\0') {}
	void Begin() {}
	void Begin(int, int, int, int) {}
	bool CanShow() { return true; }
	void Show(bool)
	{
		shownBytes = pixels;
		shownFrames++;
	}
	void SetPixelColor(uint16_t index, typename Feature::ColorObject color)
	{
		Feature::applyPixelColor(reinterpret_cast<uint8_t*>(pixels.data()), index, color);
	}
};
