#pragma once

#include <limits.h>

namespace CultureMath
{
	inline int clampToInt(long long value)
	{
		if (value > INT_MAX) return INT_MAX;
		if (value < INT_MIN) return INT_MIN;
		return static_cast<int>(value);
	}

	inline int scaledAmount(long long culture, int factor, int divisor)
	{
		if (culture <= 0 || factor <= 0) return 0;
		const long long limit = static_cast<long long>(INT_MAX) * divisor;
		if (culture > limit / factor) return INT_MAX;
		return static_cast<int>(culture * factor / divisor);
	}

	// Culture totals can contain one signed 32-bit value per player.
	inline int percent(long long culture, long long total, int extraDigits = 0)
	{
		if (total <= 0) return 0;
		const long long numerator = 100 * culture;
		long long result = numerator / total;
		if (extraDigits > 0)
		{
			long long remainder = numerator % total;
			while (extraDigits-- > 0 && (result != 0 || remainder != 0))
			{
				if (result > INT_MAX || result < INT_MIN) break;
				remainder *= 10;
				result = 10 * result + remainder / total;
				remainder %= total;
			}
		}
		return clampToInt(result);
	}
}
