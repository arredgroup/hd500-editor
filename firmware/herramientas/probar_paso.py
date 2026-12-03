"""Emula con Unicorn la rama del despachador USB del ARM parcheado (caso 0x04) y comprueba que las
palabras de la carga útil llegan, en orden y completas, a la función de envío al DSP.
También comprueba los casos límite (n=0, n demasiado grande, puntero de envío aún nulo)
y que la copia ARM sigue siendo válida para el bootloader (tamaño y suma)."""
import struct, sys
from unicorn import *
from unicorn.arm_const import *
img = open(sys.argv[1] if len(sys.argv) > 1 else '/tmp/arm_final.bin', 'rb').read()
B = 0x80580000; HOOK = 0x60000000; FIN = 0x8058E0BE
def correr(pal, envio=True):
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(B, 0x100000); u.mem_write(B, img)
    u.mem_map(0x40000000, 0x10000); u.mem_map(HOOK, 0x1000)
    u.mem_write(HOOK, b'\x70\x47')                      # bx lr
    u.mem_write(0x400059A8, struct.pack('<I', (HOOK | 1) if envio else 0))
    buf = 0x40003000; u.mem_write(buf, struct.pack(f'<{len(pal)}I', *pal))
    sp = 0x4000F000; u.mem_write(sp, struct.pack('<I', 0x04000801))   # palabra de comando en [sp]
    u.reg_write(UC_ARM_REG_SP, sp); u.reg_write(UC_ARM_REG_R0, buf)
    enviados = []
    def hk(uc, addr, size, _):
        if addr == HOOK: enviados.append(uc.reg_read(UC_ARM_REG_R0))
    u.hook_add(UC_HOOK_CODE, hk)
    u.emu_start(0x8058E038 | 1, FIN, count=200000)
    assert u.reg_read(UC_ARM_REG_SP) == sp, 'pila desbalanceada'
    return enviados
fallas = 0
msg = [0x41040002, 0x10030021, 1] + list(range(1000, 1000 + 1024))
r = correr([len(msg)] + msg); ok = r == msg; fallas += not ok
print(f'1027 palabras: {"llegan todas, en orden" if ok else "ERROR"}')
for nombre, pal, env, esperado in [('n=0', [0], True, []), ('n=1101 (excede)', [1101] + [7] * 1101, True, []),
                                   ('sin función de envío', [3, 1, 2, 3], False, []), ('n=1', [1, 0xABCD], True, [0xABCD])]:
    r = correr(pal, env); ok = r == esperado; fallas += not ok
    print(f'{nombre}: {"OK" if ok else "ERROR " + str(r[:5])}')
size = struct.unpack_from('<I', img, 8)[0]
ok = 0 < size < 0x40001 and struct.unpack_from('<I', img, 0xC)[0] == sum(struct.unpack_from(f'<{size}I', img, 0x10)) & 0xFFFFFFFF
fallas += not ok; print(f'copia ARM válida para el bootloader (tamaño {size:#x} palabras, suma): {ok}')
i = img.find(b'L6IRPASO'); print('firma en', hex(B + i), 'versión', struct.unpack_from('<I', img, i + 8)[0])
print('RESULTADO:', 'OK' if not fallas else f'{fallas} FALLAS'); sys.exit(1 if fallas else 0)
