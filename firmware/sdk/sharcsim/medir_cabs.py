"""Respuesta al impulso de los cabs GRATUITOS de la POD HD, con cada uno de sus 8 micrófonos,
ejecutando el código real de Line 6:
  1) ARM emulado (Unicorn): carga completa del preset de fábrica 'Crunch' con el cab y el micrófono
     cambiados en el búfer de edición -> mensajes SPI exactos que el ARM manda al DSP.
  2) DSP simulado (sharcsim, con SIMD): arranca, procesa esos mensajes, y se mide la posición 0x21
     (cab del amp A) con un impulso, tras 1 s de silencio para que asienten los parámetros suavizados.
Excluye los cabs de packs de pago (tabla L6TH) y no mide el bloque aparte de reflexiones (posición 0x23)."""
import csv, json, os, subprocess, sys
import numpy as np
from scipy.io import wavfile
from bloque_real import BloqueReal
HERE=os.path.dirname(os.path.abspath(__file__))
EMU=os.environ.get('ARM_EMU',os.path.join(HERE,'..','..','etapa5','arm_emu')); OUT=sys.argv[1] if len(sys.argv)>1 else 'irs_cabs'
os.makedirs(OUT,exist_ok=True)
PAGO={0x1070013,0x1070014,0x1070015,0x1070016}
MICS=['57 On Axis','57 Off Axis','409 Dyn','421 Dyn','4038 Ribbon','121 Ribbon','67 Cond','87 Cond']
cabs=[(int(r['id'],16),r['nombre']) for r in csv.DictReader(open(os.environ.get('COSTOS',os.path.join(HERE,'..','..','etapa3','costos_dsp.csv')))) if r['categoria']=='HD Cab:']
FS=48000; N=4096; filas=[]
limpia=lambda t:''.join(c if c.isalnum() else '_' for c in t).strip('_')
for mid,nombre in sorted(cabs):
    if mid in PAGO: print(f'{mid:#010x} {nombre:20s} -> excluido (pack de pago)'); continue
    for mic,micn in enumerate(MICS):
        js=f'{OUT}/msgs_{mid:08x}_{mic}.json'
        subprocess.run(['python3','cargar_modelo.py','3c0010','2'],cwd=EMU,check=True,capture_output=True,
                       env={**os.environ,'PRESET_COMPLETO':'1','MODELO':f'{mid:x}','MIC':str(mic),'SALIDA':js})
        blob=[m for m in json.load(open(js)) if m['tipo']==5 and m['palabras'][0]&0xffff==0x21]
        b=BloqueReal(js,slot=0x21); b.proceso(np.zeros(FS))
        imp=np.zeros(N,np.float32); imp[0]=0.5; h=b.proceso(imp)/0.5
        b.proceso(np.zeros(9600)); h2=b.proceso(imp)/0.5
        rep=float(np.linalg.norm(h-h2)/np.linalg.norm(h))
        cola=float((h[2048:]**2).sum()/(h**2).sum())
        wavfile.write(f'{OUT}/{mid:08x}_{limpia(nombre)}__{mic}_{limpia(micn)}.wav',FS,h[:2048].astype(np.float32))
        np.save(f'{OUT}/{mid:08x}_{mic}.npy',h)
        H=np.fft.rfft(h,16384); fr=np.fft.rfftfreq(16384,1/FS)
        db=lambda f0:round(float(20*np.log10(abs(H[np.argmin(abs(fr-f0))])+1e-12)),1)
        filas.append({'id':f'{mid:#010x}','cab':nombre,'mic':mic,'mic_nombre':micn,'palabras_blob':len(blob[0]['palabras']) if blob else 0,
                      'repetibilidad':f'{rep:.1e}','energia_fuera_2048':f'{cola:.1e}','dB_100':db(100),'dB_1k':db(1000),'dB_3k':db(3000),'dB_6k':db(6000),'dB_10k':db(10000)})
        print(f'{mid:#010x} {nombre:18s} {micn:12s} rep={rep:.0e} cola={cola:.0e}  100={db(100):6.1f} 1k={db(1000):6.1f} 3k={db(3000):6.1f} 6k={db(6000):6.1f} 10k={db(10000):6.1f} dB',flush=True)
with open(f'{OUT}/cabs.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(filas[0])); w.writeheader(); w.writerows(filas)
