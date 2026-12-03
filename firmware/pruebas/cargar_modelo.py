"""Emula en el ARM la carga de un bloque de preset hacia el DSP y captura
cada palabra que el ARM enviaría por SPI (FUN_805dce4c = 'bx r1')."""
import struct, sys, os
from unicorn import *
from unicorn.arm_const import *
HERE=os.path.dirname(os.path.abspath(__file__))
FL=open(os.environ.get('FLASH',os.path.join(HERE,'..','..','flash_dump.bin')),'rb').read()   # volcado de 8 MB (dump_flash.py)
STOP=0x7000_0000
u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
u.mem_map(0x80000000,0x800000); u.mem_write(0x80000000,FL)
for base,size in [(0x40000000,0x10000),(0xE0000000,0x200000),(0xFFE00000,0x200000),
                  (0x82000000,0x100000),(0x50000000,0x10000),(STOP,0x1000),(0,0x10000),(0x3FFFC000,0x4000)]:
    u.mem_map(base,size)
words=[]; trace=[]
SEND={0x805dce4c,0x805dce4c-0x405D2468}
def hk(uc,addr,size,_):
    if addr in SEND:
        words.append(uc.reg_read(UC_ARM_REG_R0))
        lr=uc.reg_read(UC_ARM_REG_LR); uc.reg_write(UC_ARM_REG_PC,lr)
u.hook_add(UC_HOOK_CODE,hk)
unk=set()
def badmem(uc,acc,addr,size,val,_):
    unk.add(hex(addr)); return False
u.hook_add(UC_HOOK_MEM_UNMAPPED,badmem)
def call(fn,*args,limit=5_000_000):
    for r,v in zip([UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3],args):
        u.reg_write(r,v)
    u.reg_write(UC_ARM_REG_SP,0x4000FF00); u.reg_write(UC_ARM_REG_LR,STOP|1)
    try:
        u.emu_start(fn|1,STOP,count=limit)
    except UcError as ex:
        print('ERROR',ex,'pc',hex(u.reg_read(UC_ARM_REG_PC)),'no mapeado',sorted(unk)[:5]); raise
    return u.reg_read(UC_ARM_REG_R0)
# 1) scatter-load (.data / .bss / código en RAM)
call(0x80580098)
print('RAM código copiado:', u.mem_read(0x400089E8,8).hex(), 'vs flash', FL[0x5DAE50:0x5DAE58].hex())
# 1b) conteos por categoría de L6TD (los rellena el arranque normal)
for i in range(19):
    off=struct.unpack_from('<I',FL,0x5da784+4*i)[0]
    cnt=struct.unpack_from('<I',FL,0x600000+off-4)[0]
    u.mem_write(0x40007f80+4*i,struct.pack('<I',cnt))
# 2) preset de fábrica en un buffer
P=int(sys.argv[1],16) if len(sys.argv)>1 else 0x3c0010
blk=int(sys.argv[2]) if len(sys.argv)>2 else 2
PB=0x40001498 if os.environ.get('PRESET_COMPLETO') else 0x50000000   # 0x40001498 = búfer de edición real
u.mem_write(PB,FL[P:P+0x1000])
if os.environ.get('MIC'):        # micrófono del cab del amp A (byte 0xFF8 del preset; B = 0xFF9)
    u.mem_write(PB+0xff8,bytes([int(os.environ['MIC'])]))
if os.environ.get('MODELO'):     # sustituye el modelo del bloque (mismo hueco del preset)
    u.mem_write(PB+0x28+blk*0x100,struct.pack('<I',int(os.environ['MODELO'],16)))
b=PB+0x28+blk*0x100
mid,pos=struct.unpack_from('<II',bytes(u.mem_read(PB+0x28+blk*0x100,8)),0)
print('preset',FL[P:P+16].rstrip(b' \0').decode(),'bloque',blk,'modelo',hex(mid),'pos',hex(pos))
words.clear()
import os
if os.environ.get('PRESET_COMPLETO'):
    call(0x805de5f4,PB, limit=50_000_000)
else:
    call(0x805dee64,b,PB,0,1)
    # el firmware vuelve a mandar el estado on/off del bloque al terminar de cargar el preset
    # (FUN_805de760 -> FUN_805df698(bloque, preset, 0)); aquí se hace lo mismo para este bloque
    call(0x805df698,b,PB,0)
print('palabras capturadas:',len(words))
out=[]
i=0
while i<len(words):
    h=words[i]; dst=h>>24; typ=(h>>16)&0xff; n=(h&0xffff)
    body=words[i+1:i+1+n]; i+=1+n
    out.append((dst,typ,body))
    if not os.environ.get('PRESET_COMPLETO') or os.environ.get('V'): print(f'  -> dst={dst:#x} tipo={typ} len={n}: '+' '.join(f'{w:08x}' for w in body[:8])+(' ...' if n>8 else ''))
if unk: print('accesos no mapeados',sorted(unk)[:10])
import json
json.dump([{'dst':d,'tipo':t,'palabras':bd} for d,t,bd in out],open(os.environ.get('SALIDA',f'msgs_{mid:08x}.json'),'w'))
st=struct.unpack_from('<8I',u.mem_read(0x40007F7C+0x50,32))
print('struct modelo +0x50..:',[hex(x) for x in st])
