#pragma once

// Keep the engine's VC71 STL ABI while using Clang's language support.
#define BOOST_PP_CONFIG_FLAGS() (BOOST_PP_CONFIG_STRICT())
#define BOOST_155_PP_CONFIG_FLAGS() (BOOST_155_PP_CONFIG_STRICT())
#define BOOST_NO_INTRINSIC_WCHAR_T
#define BOOST_155_NO_INTRINSIC_WCHAR_T
#include <boost155/config.hpp>
#undef BOOST_155_HAS_STDINT_H
#define PICOJSON_USE_RVALUE_REFERENCE 0
#define C2C_LEGACY_STL 1
