// Adaptador mínimo para compilar el núcleo SHARC de MAME (sharcops.hxx / compute.hxx) fuera de MAME.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdarg>
#include <cstring>
#include <cmath>
#include <string>
#include <stdexcept>
#include <iterator>
#include <algorithm>
using u8=uint8_t; using u16=uint16_t; using u32=uint32_t; using u64=uint64_t; using offs_t=uint32_t;
struct emu_timer {};
#define ATTR_COLD
template<typename T> constexpr T BIT(T x, unsigned n) { return (x >> n) & T(1); }
template<typename T> constexpr T BIT(T x, unsigned n, unsigned w) { return (x >> n) & ((T(1) << w) - 1); }
namespace util {
template<typename T> constexpr T make_bitmask(unsigned n) { return n >= sizeof(T)*8 ? T(~T(0)) : T((T(1) << n) - 1); }
template<typename T> constexpr T sext(T v, unsigned bits) { using U = typename std::make_unsigned<T>::type;
  U m = U(1) << (bits - 1); U x = U(v) & ((U(1) << bits) - 1); return T((x ^ m) - m); }
}
template<typename T> inline T fmt_arg(T a) { return a; }
inline const char *fmt_arg(const std::string &s) { return s.c_str(); }
struct emu_fatalerror : std::runtime_error {
  template<typename... A> emu_fatalerror(const char *f, const A&... a) : std::runtime_error(fmt(f, a...)) {}
  template<typename... A> static std::string fmt(const char *f, const A&... a) { char b[512]; snprintf(b, sizeof b, f, fmt_arg(a)...); return b; }
  static std::string fmt(const char *f) { return f; }
};
template<typename... A> [[noreturn]] inline void fatalerror(const char *f, const A&... a) { throw emu_fatalerror(f, a...); }
// De eminline.h de MAME (aritmética de 32x32 bits)
constexpr int64_t mul_32x32(int32_t a, int32_t b) { return int64_t(a) * int64_t(b); }
constexpr uint64_t mulu_32x32(uint32_t a, uint32_t b) { return uint64_t(a) * uint64_t(b); }
constexpr int32_t mul_32x32_shift(int32_t a, int32_t b, uint8_t shift) { return int32_t((int64_t(a) * int64_t(b)) >> shift); }
#include <bit>
