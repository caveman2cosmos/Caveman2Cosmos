#pragma once
#include <cmath>
#include <float.h>

#if defined(_MSC_VER) && _MSC_VER == 1310
// VC7.1 otherwise replaces division by 100 with an inexact float reciprocal.
#pragma optimize("p", on)
#elif defined(_MSC_VER)
#pragma float_control(precise, on, push)
#endif

// The original EXE changes x87 precision. VC7.1 can also keep nominal float
// expressions in x87 registers, while x64 rounds them through SSE stores.
// Give the shared float save field one explicit arithmetic contract.
namespace PortableGrowthMath
{
    class PrecisionScope
    {
#if defined(_M_IX86)
        unsigned int previous;
#endif
    public:
        PrecisionScope()
        {
#if defined(_M_IX86)
            previous = _controlfp(0, 0);
            _controlfp(_PC_53, _MCW_PC);
#endif
        }
        ~PrecisionScope()
        {
#if defined(_M_IX86)
            _controlfp(previous, _MCW_PC);
#endif
        }
    private:
        PrecisionScope(const PrecisionScope&);
        PrecisionScope& operator=(const PrecisionScope&);
    };

    inline float logarithm(int percent)
    {
        PrecisionScope precision;
        volatile float ratio = (100.0f + static_cast<float>(percent)) / 100.0f;
        volatile float result = static_cast<float>(std::log(static_cast<double>(ratio)));
        return result;
    }

    inline void change(float& total, int percent, bool add)
    {
        const float term = logarithm(percent);
        PrecisionScope precision;
        volatile float result = total + (add ? term : -term);
        total = result;
    }

    inline int percentage(float logarithmSum)
    {
        PrecisionScope precision;
        volatile float factor = static_cast<float>(std::exp(static_cast<double>(logarithmSum)));
        volatile float scaled = factor * 100.0f;
        volatile float result = scaled - 100.0f;
        return static_cast<int>(result);
    }
}

#if defined(_MSC_VER) && _MSC_VER == 1310
#pragma optimize("", on)
#elif defined(_MSC_VER)
#pragma float_control(pop)
#endif
