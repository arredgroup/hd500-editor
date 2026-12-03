// Simulador SHARC independiente: núcleo intérprete de MAME (Ville Linde, BSD-3-Clause), ADAPTADO al ADSP-21369
// (SIMD, registros de sistema 2136x, MANT, mapa de memoria estricto: ver ../../NOTICE) + este adaptador.
#include "sharc_min.h"
#include "sharcinternal_min.ipp"

constexpr uint32_t PCEM_ = 0x0040'0000, SSEM_ = 0x0100'0000, LSEM_ = 0x0400'0000;

void adsp21062_device::CHANGE_PC(uint32_t newpc)
{ m_core->pc = newpc; m_core->daddr = newpc; m_core->faddr = newpc+1; m_core->nfaddr = newpc+2; }

void adsp21062_device::CHANGE_PC_DELAYED(uint32_t newpc)
{ m_core->nfaddr = newpc; m_core->delay_slot1 = m_core->pc; m_core->delay_slot2 = m_core->daddr; }

void adsp21062_device::check_interrupts() {}

void adsp21062_device::build_opcode_table()     // copiado de sharc.cpp
{
	for (int i = 0; i < std::size(m_sharc_op); i++) {
		m_sharc_op[i] = &adsp21062_device::sharcop_unimplemented;
		const uint16_t op = i << 7;
		for (size_t j = 0; j < s_num_ops; j++) {
			auto &opcode = s_sharc_opcode_table[j];
			if ((opcode.op_mask & op) == opcode.op_bits) { m_sharc_op[i] = opcode.handler; break; }
		}
	}
}

static adsp21062_device::sharc_internal_state g_state;
adsp21062_device::adsp21062_device() { m_core = &g_state; build_opcode_table(); reset(); }

void adsp21062_device::reset()                  // valores de device_reset() de sharc.cpp
{
	memset(m_core, 0, sizeof(*m_core));
	m_core->fp_const.k0_0 = 0.0f; m_core->fp_const.k0_5 = 0.5f; m_core->fp_const.k1_0 = 1.0f; m_core->fp_const.k2_0 = 2.0f;
	m_core->mode1 = 0; m_core->stky = PCEM_ | SSEM_ | LSEM_; m_core->imask = 3;
	m_core->pcstkp = 0; m_core->lstkp = 0; m_core->pcstk = 0x00ffffff; m_core->curlcntr = 0xffffffff;
	m_core->status_stkp = 0; m_core->laddr.unpack(0xffffffff);
}

int adsp21062_device::step()                    // cuerpo de execute_run() de sharc.cpp, sin DMA ni depurador
{
	m_core->pc = m_core->daddr; m_core->daddr = m_core->faddr; m_core->faddr = m_core->nfaddr; m_core->nfaddr++;
	m_core->astat_old_old_old = m_core->astat_old_old; m_core->astat_old_old = m_core->astat_old; m_core->astat_old = m_core->astat;
	m_core->opcode = pm_read48(m_core->pc);
	if (!(m_core->stky & LSEM) && (m_core->pc == m_core->laddr.addr)) {
		switch (m_core->laddr.loop_type) {
		case 0:
			if ((m_core->pc - TOP_PC()) > 2) m_core->astat = m_core->astat_old_old_old;
			if (DO_CONDITION_CODE(m_core->laddr.code)) { POP_LOOP(); POP_PC(); }
			else CHANGE_PC(TOP_PC());
			m_core->astat = m_core->astat_old;
			break;
		case 1: case 2: case 3:
			--m_core->curlcntr;
			if (m_core->curlcntr == 0) { POP_LOOP(); POP_PC(); }
			else CHANGE_PC(TOP_PC());
		}
	}
	opcode_func const f = m_sharc_op[(m_core->opcode >> 39) & 0x1ff];
	if (simd()) {   /* ADAPTADOR SIMD: sólo los tipos de instrucción con PEy modelado */
		static const opcode_func ok[] = {
			&adsp21062_device::sharcop_compute_dreg_dm_dreg_pm, &adsp21062_device::sharcop_compute,
			&adsp21062_device::sharcop_compute_ureg_dmpm_premod, &adsp21062_device::sharcop_compute_ureg_dmpm_postmod,
			&adsp21062_device::sharcop_compute_dm_to_dreg_immmod, &adsp21062_device::sharcop_compute_dreg_to_dm_immmod,
			&adsp21062_device::sharcop_compute_pm_to_dreg_immmod, &adsp21062_device::sharcop_compute_dreg_to_pm_immmod,
			&adsp21062_device::sharcop_compute_ureg_to_ureg, &adsp21062_device::sharcop_imm_shift,
			&adsp21062_device::sharcop_compute_modify, &adsp21062_device::sharcop_direct_call, &adsp21062_device::sharcop_direct_jump,
			&adsp21062_device::sharcop_relative_call, &adsp21062_device::sharcop_relative_jump,
			&adsp21062_device::sharcop_indirect_jump, &adsp21062_device::sharcop_indirect_call,
			&adsp21062_device::sharcop_relative_jump_compute, &adsp21062_device::sharcop_relative_call_compute,
			&adsp21062_device::sharcop_rts, &adsp21062_device::sharcop_rti, &adsp21062_device::sharcop_do_until_counter_imm,
			&adsp21062_device::sharcop_do_until_counter_ureg, &adsp21062_device::sharcop_do_until,
			&adsp21062_device::sharcop_push_pop_stacks, &adsp21062_device::sharcop_nop, &adsp21062_device::sharcop_sysreg_bitop,
			&adsp21062_device::sharcop_modify, &adsp21062_device::sharcop_imm_to_dmpm };
		bool hay = false; for (auto g : ok) if (g == f) { hay = true; break; }
		if (!hay) throw emu_fatalerror("SIMD: tipo de instruccion %012llX no modelado en modo SIMD (pc=%06X)", (unsigned long long)m_core->opcode, m_core->pc);
	}
	(this->*f)();
	if (m_core->systemreg_latency_cycles > 0) {
		if (--m_core->systemreg_latency_cycles <= 0) systemreg_write_latency_effect();
	}
	return 1;
}

#include "sharcops.hxx"

// ---------------------------------------------------------------- interfaz C para Python
static adsp21062_device *S = nullptr;
static char g_err[512];
extern "C" {
void sim_reset() { if (!S) S = new adsp21062_device(); S->pmem.clear(); S->dmem.clear(); S->reset(); g_err[0] = 0; g_code_hi = 0; }
void sim_pm_write48(uint32_t a, uint64_t v) { S->pm_write48(a, v); }   /* pasa por el mapa de memoria */
uint64_t sim_pm_read48(uint32_t a) { auto it = S->pmem.find(a); return it == S->pmem.end() ? 0 : it->second; }
void sim_pm_write32(uint32_t a, uint32_t v) { S->pm_write32(a, v); }
void sim_dm_write(uint32_t a, uint32_t v) { S->dm_write32(a, v); }
uint32_t sim_dm_read(uint32_t a) { return S->dm_read32(a); }
void sim_set_ureg(int u, uint32_t v) { S->SET_UREG(u, v); }
uint32_t sim_get_ureg(int u) { return S->GET_UREG(u); }
const char *sim_error() { return g_err; }
uint32_t sim_pc() { return S->m_core->pc; }
void sim_vigilar(uint32_t a0, uint32_t a1) { g_vig_a0 = a0; g_vig_a1 = a1; g_vig_n = 0; g_pc_actual = &S->m_core->pc; }
uint32_t sim_vigilados(uint32_t *pc, uint32_t *dir, uint32_t *w) { for (uint32_t i = 0; i < g_vig_n; i++) { pc[i] = g_vig_pc[i]; dir[i] = g_vig_dir[i]; w[i] = g_vig_w[i]; } return g_vig_n; }
long sim_conflictos() { return g_conflictos; }
void sim_set_strict(int v) { g_mapa_estricto = v != 0; }
long sim_simd_count() { return S->simd_instr; }
uint32_t sim_mode1() { return S->m_core->mode1; }
long sim_steps_n = 0;
// Ejecuta desde `start` como una llamada: apila una dirección de retorno centinela y corre hasta volver.
// Devuelve el número de instrucciones ejecutadas, o -1 si hubo error / se agotó `max_steps`.
long sim_call(uint32_t start, long max_steps)
{
	const uint32_t SENTINEL = 0x00FFFF00;
	try {
		S->m_core->pcstkp = 0; S->m_core->stky |= PCEM_;
		S->PUSH_PC(); S->m_core->pcstk = SENTINEL;
		S->CHANGE_PC(start);
		long n = 0;
		while (n < max_steps) {
			if (S->m_core->daddr == SENTINEL) return n;
			S->step(); n++;
		}
		snprintf(g_err, sizeof g_err, "se agotó el límite de %ld instrucciones (pc=%06X)", max_steps, S->m_core->pc);
	} catch (std::exception &e) { snprintf(g_err, sizeof g_err, "%s (pc=%06X)", e.what(), S->m_core->pc); }
	return -1;
}
}
