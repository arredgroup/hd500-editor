"""Instancia un modelo de Line 6 en el DSP simulado (con los mensajes capturados del ARM)
y procesa audio por bloques de 16 muestras con su función de proceso real."""
import io, contextlib, json
import numpy as np
from arranque import boot
from alimentar import palabras, enviar
from sharcsim import L, f2u, u2f
class BloqueReal:
    def __init__(self, msgs, slot=None):
        self.s=boot(verbose=False)
        with contextlib.redirect_stdout(io.StringIO()): enviar(self.s,palabras(msgs))
        if slot is None: slot=json.load(open(msgs))[0]['palabras'][0]&0xffff
        p=L.sim_dm_read(0xB8E24+slot); d=[L.sim_dm_read(p+k) for k in range(12)]
        self.slot=slot; self.st,self.pm,self.bin,self.bout,self.fn=d[5:10]; self.instr=0
    def proceso(self, x):
        x=np.asarray(x,np.float32); y=np.zeros_like(x); s=self.s
        for b in range(len(x)//16):
            for k in range(16): L.sim_dm_write(self.bin+k,f2u(float(x[b*16+k])))
            s.set('B0',self.st); s.set('B8',self.pm); s.set('B1',self.bin); s.set('B2',self.bout)
            s.set('B15',self.fn); s.set('I7',0xB8400)
            self.instr+=s.call(self.fn,5_000_000)
            y[b*16:b*16+16]=[u2f(L.sim_dm_read(self.bout+k)) for k in range(16)]
        return y
