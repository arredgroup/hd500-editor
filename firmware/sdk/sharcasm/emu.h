// Adaptador mínimo para compilar el desensamblador SHARC de MAME fuera de MAME.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdarg>
#include <string>
#include <ostream>
#include <iterator>
using u8=uint8_t; using u16=uint16_t; using u32=uint32_t; using u64=uint64_t; using offs_t=uint32_t;
namespace util {
template<typename T> inline T sext(T v, int bits){ T m=T(1)<<(bits-1); v&=(T(1)<<bits)-1; return (v^m)-m; }
inline std::string vfmt(const char*f, va_list ap){ char b[512]; vsnprintf(b,sizeof b,f,ap); return b; }
inline std::string string_format(const char*f,...){ va_list ap; va_start(ap,f); auto s=vfmt(f,ap); va_end(ap); return s; }
inline void stream_format(std::ostream&o,const char*f,...){ va_list ap; va_start(ap,f); o<<vfmt(f,ap); va_end(ap); }
class disasm_interface {
public:
  struct data_buffer { u64 r64(offs_t) const { return 0; } };
  enum : u32 { SUPPORTED=0x80000000, STEP_OVER=0x20000000, STEP_OUT=0x40000000, STEP_COND=0x10000000 };
  static constexpr u32 step_over_extra(u32 n){ return n<<16; }
  virtual ~disasm_interface()=default;
  virtual u32 opcode_alignment() const=0;
  virtual offs_t disassemble(std::ostream&,offs_t,const data_buffer&,const data_buffer&)=0;
};
}
