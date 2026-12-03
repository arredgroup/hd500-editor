// Oráculo: expone el desensamblador SHARC de MAME (BSD-3) a Python vía ctypes.
#include "emu.h"
#include "sharc_dasm.h"
#include <sstream>
#include <cstring>
static sharc_disassembler *D = nullptr;
static sharc_disassembler &dis(){ if(!D) D = new sharc_disassembler(); return *D; }
static std::string text(uint32_t pc, uint64_t op){ std::ostringstream s; dis().disassemble_one(s, pc, op); return s.str(); }
extern "C" {
// Desensambla una instrucción de 48 bits.
int sd_dis(uint32_t pc, uint64_t op, char *out, int n){
  std::string t = text(pc, op); strncpy(out, t.c_str(), n-1); out[n-1]=0; return (int)t.size(); }
// Busca un campo de cálculo (23 bits) cuyo texto sea exactamente `want`.
// Para cada valor fijo candidato, prueba todas las combinaciones de los bits libres.
int sd_solve_compute(const char *want, const uint32_t *fixed, int nfixed, uint32_t free_mask, uint32_t *out){
  const uint64_t base = (0x01ULL<<40) | (31ULL<<33);       // tipo 2 sin condición: imprime solo el cálculo
  std::string w(want);
  for(int k=0;k<nfixed;k++){
    uint32_t sub = 0;
    do {
      uint32_t comp = fixed[k] | sub;
      if(comp && text(0, base | comp) == w){ *out = comp; return 1; }
      sub = (sub - free_mask) & free_mask;                  // siguiente subconjunto de free_mask
    } while(sub);
  }
  return 0; }
// Cuenta cuántos campos de cálculo distintos producen exactamente `want` (se detiene en `limit`).
int sd_count_compute(const char *want, const uint32_t *fixed, int nfixed, uint32_t free_mask, int limit, uint32_t *found){
  const uint64_t base = (0x01ULL<<40) | (31ULL<<33);
  std::string w(want); int n = 0;
  for(int k=0;k<nfixed;k++){
    uint32_t sub = 0;
    do {
      uint32_t comp = fixed[k] | sub;
      if(comp && text(0, base | comp) == w){ if(n < limit) found[n] = comp; if(++n >= limit) return n; }
      sub = (sub - free_mask) & free_mask;
    } while(sub);
  }
  return n; }
}
