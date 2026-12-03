import sys, numpy as np
from bloque_real import BloqueReal
from sharcsim import L,u2f
b=BloqueReal(sys.argv[1], slot=int(sys.argv[2],16))
print('slot:',hex(b.st),hex(b.pm),hex(b.bin),hex(b.bout),hex(b.fn))
st=b.st; n=L.sim_dm_read(st); print('subbloques',n)
E_=[[L.sim_dm_read(st+0x3f+5*i+k) for k in range(5)] for i in range(n)] if b.fn==0x9075b else []
for e in E_: print('  ',[hex(x) for x in e])
eq=[(round(u2f(L.sim_dm_read(a+6)),1),round(u2f(L.sim_dm_read(a+7)),2),round(u2f(L.sim_dm_read(a+8)),3)) for a,_,_,_,f in E_ if f==0x90ada]
print('EQ',eq)
b.proceso(np.zeros(4800)); imp=np.zeros(4096,np.float32); imp[0]=.5; h=b.proceso(imp)/.5
H=np.fft.rfft(h,16384); fr=np.fft.rfftfreq(16384,1/48000)
print('pico',float(abs(h).max()),[ (f, round(float(20*np.log10(abs(H[np.argmin(abs(fr-f))])+1e-12)),1)) for f in [100,500,1000,2000,3000,5000,8000,10000,15000]])
np.save('h_full.npy',h)
