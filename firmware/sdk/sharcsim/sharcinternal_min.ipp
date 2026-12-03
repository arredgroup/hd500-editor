// license:BSD-3-Clause
// copyright-holders:Ville Linde
#ifndef MAME_CPU_SHARC_SHARCINTERNAL_IPP
#define MAME_CPU_SHARC_SHARCINTERNAL_IPP

#include "sharc_min.h"

#include <algorithm>


// constants for IEEE754 single-precision float format
constexpr uint32_t  FLOAT_CANONICAL_NAN     = 0xffffffff;
constexpr uint32_t  FLOAT_INFINITY          = 0x7f800000;
constexpr uint32_t  FLOAT_SIGN_MASK         = 0x80000000;
constexpr uint32_t  FLOAT_EXPONENT_MASK     = 0x7f800000;
constexpr uint32_t  FLOAT_MANTISSA_MASK     = 0x007fffff;
constexpr unsigned  FLOAT_SIGN_SHIFT        = 31;
constexpr unsigned  FLOAT_EXPONENT_SHIFT    = 23;
constexpr unsigned  FLOAT_EXPONENT_BITS     = 8;
constexpr int       FLOAT_EXPONENT_BIAS     = 127;


struct alignas(16) adsp21062_device::sharc_internal_state
{
	struct alignas(16) SHARC_DAG
	{
		uint32_t i[8];
		uint32_t m[8];
		uint32_t b[8];
		uint32_t l[8];
	};

	struct SHARC_LADDR
	{
		uint32_t addr;
		uint32_t code;
		uint32_t loop_type;

		uint32_t pack() const
		{
			return (loop_type << 30) | (code << 24) | addr;
		}

		void unpack(uint32_t in)
		{
			addr = BIT(in, 0, 24);
			code = BIT(in, 24, 5);
			loop_type = BIT(in, 30, 2);
		}
	};

	struct ASTAT_DRC
	{
		union
		{
			struct
			{
				uint32_t az;
				uint32_t av;
				uint32_t an;
				uint32_t ac;
				uint32_t as;
				uint32_t ai;
				uint32_t mn;
				uint32_t mv;
				uint32_t mu;
				uint32_t mi;
				uint32_t sv;
				uint32_t sz;
				uint32_t ss;
				uint32_t btf;
				uint32_t af;
				uint32_t cacc;
			};
			uint64_t flags64[8];
		};

		void clear()
		{
			std::fill(std::begin(flags64), std::end(flags64), 0);
		}

		uint32_t pack() const
		{
			return
					((az << AZ_SHIFT) & AZ) |
					((av << AV_SHIFT) & AV) |
					((an << AN_SHIFT) & AN) |
					((ac << AC_SHIFT) & AC) |
					((as << AS_SHIFT) & AS) |
					((ai << AI_SHIFT) & AI) |
					((mn << MN_SHIFT) & MN) |
					((mv << MV_SHIFT) & MV) |
					((mu << MU_SHIFT) & MU) |
					((mi << MI_SHIFT) & MI) |
					((sv << SV_SHIFT) & SV) |
					((sz << SZ_SHIFT) & SZ) |
					((ss << SS_SHIFT) & SS) |
					((btf << BTF_SHIFT) & BTF) |
					((af << AF_SHIFT) & AF) |
					((cacc << 24) & 0xff00'0000);
		}

		void unpack(uint32_t in)
		{
			az = BIT(in, AZ_SHIFT);
			av = BIT(in, AV_SHIFT);
			an = BIT(in, AN_SHIFT);
			ac = BIT(in, AC_SHIFT);
			as = BIT(in, AS_SHIFT);
			ai = BIT(in, AI_SHIFT);
			mn = BIT(in, MN_SHIFT);
			mv = BIT(in, MV_SHIFT);
			mu = BIT(in, MU_SHIFT);
			mi = BIT(in, MI_SHIFT);
			sv = BIT(in, SV_SHIFT);
			sz = BIT(in, SZ_SHIFT);
			ss = BIT(in, SS_SHIFT);
			btf = BIT(in, BTF_SHIFT);
			af = BIT(in, AF_SHIFT);
			cacc = BIT(in, 24, 8);
		}
	};


	SHARC_REG r[16];
	SHARC_REG reg_alt[16];
	SHARC_REG s[16];          /* ADAPTADOR 2136x: registros de PEy (S0-S15) */
	uint32_t astaty, stkyy;   /* ADAPTADOR 2136x */
	uint64_t mrf_y, mrb_y;    /* ADAPTADOR 2136x */

	uint32_t pc;
	uint64_t mrf;
	uint64_t mrb;

	uint32_t pcstack[30];
	uint32_t lcstack[6];
	uint32_t lastack[6];
	uint32_t lstkp;

	uint32_t faddr;
	uint32_t daddr;
	uint32_t pcstk;
	uint32_t pcstkp;
	SHARC_LADDR laddr;
	uint32_t curlcntr;
	uint32_t lcntr;
	uint8_t extdma_shift;
	uint32_t iop_write_num;
	uint32_t iop_data;

	/* Data Address Generator (DAG) */
	SHARC_DAG dag1;     // (DM bus)
	SHARC_DAG dag2;     // (PM bus)
	SHARC_DAG dag1_alt;
	SHARC_DAG dag2_alt;

	SHARC_DMA_REGS dma[12];

	/* System registers */
	uint32_t mode1;
	uint32_t mode2;
	uint32_t astat;
	uint32_t stky;
	uint32_t irptl;
	uint32_t imask;
	uint32_t imaskp;
	uint32_t ustat1;
	uint32_t ustat2;

	uint32_t flag[4];

	uint32_t syscon;
	uint32_t sysstat;

	struct
	{
		uint32_t mode1;
		uint32_t astat;
	} status_stack[5];
	int32_t status_stkp;

	uint64_t px;

	int icount;
	uint64_t opcode;

	uint32_t nfaddr;

	int32_t idle;
	int32_t irq_pending;
	int32_t active_irq_num;

	SHARC_DMA_OP dma_op[12];
	uint32_t dma_status;
	bool write_stalled;

	int32_t interrupt_active;

	uint32_t iop_delayed_reg;
	uint32_t iop_delayed_data;
	emu_timer *delayed_iop_timer;

	uint32_t delay_slot1, delay_slot2;

	int32_t systemreg_latency_cycles;
	int32_t systemreg_latency_reg;
	uint32_t systemreg_latency_data;
	uint32_t systemreg_previous_data;

	uint32_t astat_old;
	uint32_t astat_old_old;
	uint32_t astat_old_old_old;

	uint32_t arg0;
	uint32_t arg1;
	uint32_t arg2;
	uint32_t arg3;

	uint64_t arg64;
	uint32_t mode1_delay_data;

	ASTAT_DRC astat_drc;
	ASTAT_DRC astat_drc_copy;
	ASTAT_DRC astat_delay_copy;
	uint32_t dreg_temp;
	uint32_t dreg_temp2;
	uint32_t jmpdest;
	uint32_t temp_return;

	struct
	{
		float k0_0;
		float k0_5;
		float k1_0;
		float k2_0;
	} fp_const;

	uint32_t m_max_sram_pc[2];
	uint32_t force_recompile;
	uint32_t cache_dirty;
};


// SHARC memory operations

// When PM bus is used to transfer 32-bit data, it is aligned to the upper 32 bits of the bus
// ---- Modelo de memoria ADSP-2136x (adaptador, no es MAME) ----
// - Instrucciones de 48 bits: 0x90000-0x97FFF (bloque 0) en pmem.
// - Datos de 32 bits: un único espacio (dmem) compartido por los buses DM y PM.
// - Vista de 16 bits ("short word") 0x120000-0x1FFFFF: la dirección S es la mitad (S&1: 0 baja, 1 alta)
//   de la palabra normal S>>1 (p. ej. 0x1C0000 <-> 0xE0000, bloque 3).
static inline bool is_code(uint32_t a) { return a >= 0x90000 && a < 0x98000; }
/* ADAPTADOR: mapa de memoria real del ADSP-21369 (hoja de datos, tabla "Internal Memory Space").
   Palabra normal: bloque 0 0x98000-0x9DFFF, bloque 1 0xB8000-0xBDFFF, bloque 2 0xC0000-0xC1FFF, bloque 3 0xE0000-0xE1FFF.
   Instrucción (48 bits): bloque 0 0x90000-0x93FFF (bloque 1 0xB0000-0xB3FFF). Palabra corta = 2x palabra normal.
   El código del bloque 0 y sus palabras normales son la MISMA memoria: 1 instrucción = 1,5 palabras.
   Con g_mapa_estricto, un acceso fuera del mapa o que pise código detiene la simulación. */
static bool g_mapa_estricto = true;
long g_conflictos = 0;
int bloque_ram(uint32_t a)   /* bloque de RAM interna de una dirección de datos (-1 si externa/IOP) */
{
	if (a >= 0x120000 && a < 0x200000) a >>= 1;
	if (a >= 0x98000 && a < 0x9E000) return 0;
	if (a >= 0xB8000 && a < 0xBE000) return 1;
	if (a >= 0xC0000 && a < 0xC2000) return 2;
	if (a >= 0xE0000 && a < 0xE2000) return 3;
	return -1;
}
static uint32_t g_code_hi = 0;      /* última dirección de código cargada */
static inline bool nw_valida(uint32_t a)
{
	return a < 0x40000 || (a >= 0x98000 && a < 0x9E000) || (a >= 0xB8000 && a < 0xBE000) ||
	       (a >= 0xC0000 && a < 0xC2000) || (a >= 0xE0000 && a < 0xE2000) || a >= 0x200000;
}
static uint32_t g_vig_a0 = 1, g_vig_a1 = 0, g_vig_n = 0, g_vig_pc[64], g_vig_dir[64], g_vig_w[64];
uint32_t *g_pc_actual = nullptr;
static inline void chk_dm(uint32_t a, bool escritura)
{
	if (a >= g_vig_a0 && a < g_vig_a1 && g_vig_n < 64) {   /* ADAPTADOR: vigilancia de accesos a un rango */
		g_vig_pc[g_vig_n] = g_pc_actual ? *g_pc_actual : 0; g_vig_dir[g_vig_n] = a; g_vig_w[g_vig_n] = escritura; g_vig_n++;
	}
	if (!g_mapa_estricto) return;
	uint32_t const nw = (a >= 0x120000 && a < 0x200000) ? (a >> 1) : a;
	if (!nw_valida(nw)) throw emu_fatalerror("MAPA: acceso a %06X fuera de la memoria del ADSP-21369", a);
	if (escritura && nw >= 0x98000 && nw < 0x9E000 && g_code_hi >= 0x90000 &&
	    0x90000 + (nw - 0x98000) * 2 / 3 <= g_code_hi)
		throw emu_fatalerror("MAPA: escritura de datos en %06X pisa código (código hasta %06X)", a, g_code_hi);
}
static inline void chk_pm48(uint32_t a)
{
	if (g_mapa_estricto && !((a >= 0x90000 && a < 0x94000) || (a >= 0xB0000 && a < 0xB4000)))
		throw emu_fatalerror("MAPA: instrucción en %06X fuera de la memoria de código del ADSP-21369", a);
}
static inline bool is_short(uint32_t a) { return a >= 0x120000 && a < 0x200000; }
inline uint32_t adsp21062_device::dm_read32(uint32_t address)
{
	chk_dm(address, false);
	if (is_short(address)) {
		auto it = dmem.find(address >> 1); uint32_t v = it == dmem.end() ? 0 : it->second;
		return (address & 1) ? (v >> 16) : (v & 0xffff);
	}
	auto it = dmem.find(address); return it == dmem.end() ? 0 : it->second;
}
inline void adsp21062_device::dm_write32(uint32_t address, uint32_t data)
{
	chk_dm(address, true);
	if (is_short(address)) {
		uint32_t &v = dmem[address >> 1];
		v = (address & 1) ? ((v & 0x0000ffff) | (data << 16)) : ((v & 0xffff0000) | (data & 0xffff));
		return;
	}
	dmem[address] = data;
}
inline uint32_t adsp21062_device::pm_read32(uint32_t address)
{
	if (is_code(address)) { chk_pm48(address); auto it = pmem.find(address); return it == pmem.end() ? 0 : uint32_t(it->second >> 16); }
	return dm_read32(address);
}
inline void adsp21062_device::pm_write32(uint32_t address, uint32_t data)
{
	if (is_code(address)) { chk_pm48(address); pmem[address] = (pmem[address] & 0xffffULL) | (uint64_t(data) << 16); return; }
	dm_write32(address, data);
}
inline uint64_t adsp21062_device::pm_read48(uint32_t address)
{
	chk_pm48(address);
	auto it = pmem.find(address); return it == pmem.end() ? 0 : it->second;
}
inline void adsp21062_device::pm_write48(uint32_t address, uint64_t data)
{
	chk_pm48(address);
	if (address < 0x94000 && address > g_code_hi) g_code_hi = address;
	pmem[address] = data & 0xffffffffffffULL;
}

// helper functions

constexpr int float_get_unbiased_exponent(uint32_t f)
{
	return int(int32_t(BIT(f, FLOAT_EXPONENT_SHIFT, FLOAT_EXPONENT_BITS)) - FLOAT_EXPONENT_BIAS);
}

constexpr uint32_t float_make_biased_exponent(int exponent)
{
	return uint32_t((exponent + FLOAT_EXPONENT_BIAS) & util::make_bitmask<int>(FLOAT_EXPONENT_BITS)) << FLOAT_EXPONENT_SHIFT;
}


// opcode fields

constexpr unsigned  op_get_subop(uint64_t opcode)     { return unsigned(BIT(opcode, 40, 5)); }
constexpr uint32_t  op_get_compute(uint64_t opcode)   { return uint32_t(BIT(opcode, 0, 23)); }

constexpr unsigned  op_get_cond(uint64_t opcode)      { return unsigned(BIT(opcode, 33, 5)); }

// PARCHE ADSP-2136x (tipo 5): origen = bits 43:38 (alta) y 32:31 (baja); condición = bits 37:33.
constexpr unsigned  op_get_ureg_src(uint64_t opcode)  { return unsigned((BIT(opcode, 38, 6) << 2) | BIT(opcode, 31, 2)); }
constexpr unsigned  op_get_cond_ureg(uint64_t opcode) { return unsigned(BIT(opcode, 33, 5)); }
constexpr unsigned  op_get_ureg_dst(uint64_t opcode)  { return unsigned(BIT(opcode, 23, 8)); }

constexpr int       op_get_reladdr(uint64_t opcode)   { return util::sext(unsigned(opcode >> 27), 6); }

constexpr unsigned  op_get_dmi(uint64_t opcode)       { return unsigned(BIT(opcode, 41, 3)); }
constexpr unsigned  op_get_dmm(uint64_t opcode)       { return unsigned(BIT(opcode, 38, 3)); }
constexpr unsigned  op_get_pmi(uint64_t opcode)       { return unsigned(BIT(opcode, 30, 3)); }
constexpr unsigned  op_get_pmm(uint64_t opcode)       { return unsigned(BIT(opcode, 27, 3)); }

constexpr unsigned  op_get_jump_b(uint64_t opcode)    { return unsigned(BIT(opcode, 39)); }
constexpr unsigned  op_get_jump_la(uint64_t opcode)   { return unsigned(BIT(opcode, 38)); }
constexpr unsigned  op_get_jump_j(uint64_t opcode)    { return unsigned(BIT(opcode, 26)); }
constexpr unsigned  op_get_jump_e(uint64_t opcode)    { return unsigned(BIT(opcode, 25)); }
constexpr unsigned  op_get_jump_ci(uint64_t opcode)   { return unsigned(BIT(opcode, 24)); }

constexpr unsigned  op_get_rs(uint64_t opcode)        { return unsigned(BIT(opcode, 12, 4)); }
constexpr unsigned  op_get_ra(uint64_t opcode)        { return unsigned(BIT(opcode, 8, 4)); }

#endif // MAME_CPU_SHARC_SHARCINTERNAL_IPP
