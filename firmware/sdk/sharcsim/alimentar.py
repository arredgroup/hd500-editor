"""Mete en la cola SPI del DSP simulado los mensajes que el ARM emulado envió al cargar un modelo."""
import json, sys
from arranque import boot
from sharcsim import L
RD, WR, BUF, LEN = 0xC0300, 0xC0301, 0xC0302, 0x1300
def palabras(path):
    out=[]
    for m in json.load(open(path)):
        out.append((m['dst']<<24)|(m['tipo']<<16)|len(m['palabras'])); out+=m['palabras']
    return out
def enviar(s, ws, verbose=True):
    i=0
    while i<len(ws):
        rd=L.sim_dm_read(RD); wr=L.sim_dm_read(WR)
        libre=LEN-1-((wr-rd)%LEN)
        k=min(libre,len(ws)-i)
        for w in ws[i:i+k]:
            L.sim_dm_write(wr,w); wr=BUF+((wr-BUF+1)%LEN)
        L.sim_dm_write(WR,wr); i+=k
        while L.sim_dm_read(RD)!=L.sim_dm_read(WR):
            r0=L.sim_dm_read(RD)
            n=s.call(0x9035C, 50_000_000)
            if verbose: print(f'    parser: {n} instr, consumió {(L.sim_dm_read(RD)-r0)%LEN} palabras')
            if L.sim_dm_read(RD)==r0: print('    sin avance'); break
if __name__=='__main__':
    s=boot(verbose=False)
    print('punteros cola tras arranque:',hex(L.sim_dm_read(RD)),hex(L.sim_dm_read(WR)))
    if L.sim_dm_read(RD)==0: L.sim_dm_write(RD,BUF); L.sim_dm_write(WR,BUF)
    for p in sys.argv[1:]:
        ws=palabras(p); print(p,len(ws),'palabras'); enviar(s,ws)
