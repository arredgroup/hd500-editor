# Firmware propio para la POD HD Desktop (experimental)

> **English summary.** This fork adds a builder that takes the *official* POD HD Desktop firmware file (`.phf`,
> supplied by you) and produces a new one with: user IR cabs (384-tap SIMD convolution on the SHARC DSP, ~3.3 % DSP
> each), new effect models written in SHARC assembly, and a USB passthrough command to audition IRs live. Line 6's
> DSP program and paid content are left untouched; code and models are only *added*. Verified in emulation
> (ARM bootloader + ARM firmware in Unicorn, DSP in a MAME-derived SHARC simulator) and **on a real POD HD Desktop**
> (Dec 2026: official firmware reinstalled, then a user IR replacing a cab, installed from the app in 45 s).

Este documento explica qué hace el firmware propio, cómo generarlo e instalarlo, cómo volver al oficial, qué se
verificó y qué no. Para escribir efectos nuevos, ver [`firmware/README.md`](../firmware/README.md).

## Qué añade

| | |
|---|---|
| **Cabs IR del usuario** | Cada "cab IR" es un modelo de cab nuevo (`HD Cab: <nombre>`) con hasta 8 IR, una por posición de micrófono del pedal. Convolución de 384 coeficientes (8 ms a 48 kHz) en SIMD: 3,3 % del DSP. Funcionan en el amplificador A y en el B a la vez. |
| **Efectos nuevos** | Modelos de efecto escritos en ensamblador SHARC, con perillas propias (curvas de 9 puntos). Incluidos: **Centavo** y **Obsesivo** (overdrives inspirados en un Klon Centaur y un Fulltone OCD) y **Cielo** (reverb modulada inspirada en las de un Strymon BigSky); ejemplos: *Decimador* y *Ganancia limpia*. Ver [Efectos incluidos](#efectos-incluidos). |
| **IR en vivo** | Comando USB 0x04 "paso al DSP": el editor manda una IR nueva al cab IR que suena, sin reflashear (dura hasta recargar el preset). |
| **Nada de pago** | La tabla L6TH y los modelos de los paquetes de pago no se modifican ni se habilitan. Todos los modelos de Line 6 siguen igual. |

NAM (Neural Amp Modeler) no es viable en este DSP: un modelo NAM "nano" necesita varias veces la capacidad total del
ADSP-21369 a 48 kHz. Las IR sí caben.

## Biblioteca de cabs IR (flujo recomendado)

**Archivo ▸ IR cabs (HD Desktop)…** reúne todo en un solo lugar:

1. **Importar el `.phf` oficial** una vez. La app lo guarda como respaldo exacto de todos los cabs de Line 6
   (los cabs de Line 6 son modelos, no IR: restaurar uno = volver a usar su receta original, bit a bit).
2. **Reemplazar** un cab gratuito con tu IR (1 WAV con variantes por micrófono, o hasta 8 WAV, uno por micrófono),
   con nombre nuevo opcional. Todos los presets que usan ese cab —también los de fábrica— suenan con tu IR, y el
   micrófono del preset elige cuál de los 8. Los 4 cabs de pago no se pueden reemplazar.
3. **Añadir** cabs IR nuevos: reciben un id fijo (`0x01070017`, `0x01070018`, …) que nunca se reutiliza, para que los
   presets que los usan no cambien de cab aunque borres otros.
4. **Escuchar** al instante (▶ A / ▶ B) por USB, sin instalar, si la pedalera ya tiene el firmware propio.
5. **Sync pedal…**: genera el firmware con toda la biblioteca (y los efectos elegidos) desde el `.phf` oficial y lo
   instala. La app recuerda lo instalado y avisa cuando hay cambios pendientes.

El editor muestra los cabs reemplazados con su nombre nuevo y los cabs nuevos en el selector de cabs del preset.

Capacidad (tabla de modelos de 1,5 MB, ~535 KB libres): ~20 cabs con 8 IR distintas (≈26 KB cada uno) o ~120 si cada
uno usa una sola IR sin variantes (se guarda una vez y los 8 micrófonos apuntan a ella). En un preset suenan 2 IR a la
vez (amplificadores A y B), 3,3 % del DSP cada una. Los datos se guardan en `~/.local/share/hd500-editor/firmware/`.

## Generar el firmware

Necesitas el `.phf` oficial de tu pedal (el que instala Line 6 Monkey / el actualizador; el repositorio **no** lo
incluye). Desde el editor: **Archivo ▸ Custom firmware (HD Desktop)…**

1. Elige el `.phf` oficial.
2. Activa los efectos que quieras (comparten 512 instrucciones de RAM de programa libres en el DSP).
3. Añade cabs IR: 1 a 8 WAV por cab. **Con un solo WAV**, la app genera las 8 variantes de micrófono (opción
   *Mic variants*, activa por defecto): aplica a tu IR el color medio de cada mic del pedal relativo al mic con que la
   grabaste (*Recorded with*, por defecto 57 On Axis; esa posición queda igual a tu IR). Las curvas se midieron en los
   17 cabs gratuitos del pedal (`firmware/herramientas/curvas_mic.json`): con ellas el error frente al mic real baja de
   3,2 a 2,2 dB de media por bandas de tercio de octava; es una aproximación, no un micrófono real.
   Cada WAV puede tener cualquier frecuencia de muestreo y formato PCM/float (se pasan a 48 kHz con el
   mismo filtro que `scipy.signal.resample_poly`, se recortan a 384 muestras con un final suave y se normalizan a
   energía 1, para que todas suenen al mismo nivel).
4. **Build firmware** guarda `<nombre>-custom.phf` y muestra el informe de verificación.

Desde la terminal (misma lógica, en JavaScript o en la referencia en Python, que producen la misma imagen byte a byte):

```sh
node tools/build-firmware.mjs firm.phf mio.phf --efecto conv_ir --efecto decimador --ir "Mi 4x12:mic1.wav,mic2.wav"
python3 firmware/herramientas/fwbuild.py firm.phf mio.phf \
  --efecto firmware/efectos/conv_ir --efecto firmware/efectos/decimador \
  --ir "Mi 4x12:mic1.wav,mic2.wav,mic3.wav"
```

## Instalar y volver atrás

Line 6 Monkey (el instalador oficial) es una app de 32 bits que no funciona en ningún macOS actual. Por eso el editor
trae **su propio instalador**, que usa el modo actualización que ya lleva el firmware del pedal (el mismo que usa
Monkey a través del driver de Line 6). Sólo para la POD HD Desktop (USB `0e41:4156`).

1. Guarda una copia del `.phf` oficial.
2. En el panel, tras **Build firmware**, pulsa **Install on the pedal…** (o **Install .phf on the pedal…** para un
   archivo ya generado), marca la confirmación y espera unos minutos sin desconectar el pedal.
3. Al terminar, apaga y enciende el pedal (igual que con Monkey).

Para volver: instala del mismo modo el `.phf` oficial.

Qué escribe: **sólo** el programa principal (copia ARM 1) y la tabla de modelos (L6TD). No toca la copia ARM 2 de
respaldo, ni la tabla L6TH, ni tus presets. Como en una actualización oficial, el pedal borra al entrar en el modo
actualización una zona de datos temporales (`0xA0000–0xB9FFF`) y registra las sumas nuevas en su tabla de regiones.

Si se corta mientras escribe el programa principal, el cargador de arranque ve la copia 1 incompleta y arranca la
copia 2 (que no se toca): se puede reintentar. Si se corta escribiendo la tabla de modelos, el pedal detecta al
arrancar que su suma no coincide con la registrada (comportamiento de Line 6, no probado aquí). En el peor caso, el
ARM se puede reprogramar por JTAG.

## Efectos incluidos

Aparecen en el selector de pedales del editor (marcados *Custom firmware*) cuando están activados en la biblioteca
(menú *IR cabs (HD Desktop)…* → *Effects in the firmware*). Usan la ficha de un modelo de Line 6 como "donante":
el pedal muestra las perillas de ese modelo, que aquí controlan otra cosa.

| Modelo | Paquete | Donante | Perillas |
|---|---|---|---|
| **Centavo** (tipo Klon) | `overdrive` | Screamer | Drive (ganancia ×1–×50 y mezcla limpia → saturada), Bass (corte 400–40 Hz), Tone (1,5–12 kHz), Treble (brillo), Output |
| **Obsesivo** (tipo OCD) | `overdrive` | Screamer | Drive (×2–×200, recorte asimétrico), Bass (300–30 Hz), Tone (0,8–8 kHz), Treble, Output |
| **Cielo** (tipo BigSky) | `cielo` | Hall | Decay (≈1–20 s), Predelay (5–200 ms), Tone (amortiguación 1,5–12 kHz), Mix |

- **Overdrive** (143 instrucciones, 1,06 % del DSP): paso alto de entrada, recorte cúbico suave con antialiasing de
  primer orden (ADAA), tono con inclinación, mezcla limpia/saturada y bloqueo de continua. Los dos modelos comparten
  el motor y difieren en sus curvas y parámetros fijos (`"fijos"` en `efecto.json`).
- **Cielo** (187 instrucciones, 3,4 % del DSP sin contar la latencia de la SDRAM): predelay, 4 difusores pasa-todo y
  una red de 4 líneas (FDN, mezcla de Hadamard) con lectura modulada por un LFO lento (interpolación lineal) y
  amortiguación de agudos. Usa un anillo de 32 K palabras en la SDRAM: la inicialización del sub-bloque devuelve
  `R0 = 32` bloques de 1 K y lee el primero en `DM(0xA, I1)` — el mismo mecanismo que las reverbs de Line 6 (la Hall
  pide ~90 bloques). El motor los reparte uno tras otro, así que no pisa la memoria de otros efectos del preset.
- Con IR + overdrives + Cielo quedan 17 de las 512 instrucciones libres. Los ejemplos *Decimador* y *Ganancia
  limpia* usan la misma memoria y no se pueden combinar con ellos (el constructor y la app lo impiden).

## Cómo funciona (resumen técnico)

El `.phf` es un contenedor IFF (`FORM`/`L6FF`: `HEAD` con MD5, `dinf`, `data` comprimido con zlib) que lleva una
imagen `L6IA` con 15 secciones; cada sección lleva la suma de sus palabras y una suma de sumas parciales. Sólo se
cambian **dos** secciones:

**1. Copia 1 del programa ARM** (LPC2220, enlazada en `0x80580000`). Se añade código Thumb tras el final de la imagen
(la flash está libre hasta `0x5FC000`, donde empieza L6TH):
- `paso_dsp`: el comando USB 0x04 era un manejador vacío (`bx lr`); ahora reenvía la carga `[n, palabras…]` (n ≤ 1100) al
  DSP por SPI con la función de envío del propio ARM.
- `envio_dsp`: al arrancar, el ARM manda al DSP su programa (formato de carga de ADI) en una llamada; esa llamada se
  sustituye por: flujo original hasta antes de `FINAL_INIT` → **nuestros bloques** → `FINAL_INIT` y tabla de vectores
  originales. Los bytes del programa DSP de Line 6 no cambian; sólo se insertan bloques.
- Firma `L6IRPASO` + versión, tamaño y suma de la copia.

**2. Tabla de modelos L6TD.** Se añaden entradas (los índices de las categorías afectadas se reubican al final):
- cab IR: descripción `HD Cab:` + receta compuesta `DCS6` con 8 variantes (una por micrófono: modelo DSP `0x802`
  + 384 pares *coeficiente*) y las variantes 8/9 copiadas de un cab existente.
- efecto: descripción clonada del modelo donante (nombres de perillas que muestra el pedal), id y nombre propios, y
  receta `DMS6` con el modelo DSP del efecto y una curva de 9 puntos por perilla.

**En el DSP** (ADSP-21369) el código propio vive en la única RAM de programa libre, `0x93E00–0x93FFF` (512
instrucciones; el código de Line 6 termina en `0x93DF2`). Los efectos se enganchan al **motor de modelos** de Line 6
mediante entradas vacías de sus tablas de plantillas en SDRAM: una plantilla de *modelo* (constructor que encadena
sub-bloques) y una de *sub-bloque* (`[parámetro, inicialización, proceso, tamaño de estado, …]`). El motor reserva el
estado, llama a la inicialización, aplica los parámetros de la receta y llama al proceso cada 16 muestras.

La convolución guarda los coeficientes en la posición *compañera* del cab que Line 6 nunca usa (camino A →
`0xC18B8`, camino B → `0xE0415`): están en otro bloque de RAM que la historia, sin conflictos de acceso, y así ambos
amplificadores pueden tener IR a la vez.

## Qué se verificó

**En la pedalera real (POD HD Desktop, macOS 15 en Apple Silicon, diciembre de 2026):** reinstalación del firmware
oficial con el instalador de la app (45 s; el pedal arranca, presets y setlists intactos) y firmware propio con una IR
del usuario reemplazando "412 Greenback 25" con variantes por micrófono: el cab aparece como "Palau IR" y suena con
la IR. El sondeo previo de sólo lectura detectó que los mensajes al ARM llevan la dirección 0x40 (0x41 es el DSP).

**En emulación:**

`firmware/pruebas/e2e.py` (necesita tu `.phf` y un volcado de la flash de tu pedal; ninguno se distribuye):

| Paso | Resultado |
|---|---|
| Cargador de arranque emulado (Unicorn) con la flash nueva | salta a la copia 1 (`0x80580010`); con la copia 1 corrupta, a la copia 2 |
| ARM emulado manda el programa al DSP | 50 032 palabras = original + 342 de bloques propios; memoria resultante idéntica salvo lo previsto |
| ARM emulado carga un preset con el cab IR (cada micrófono) | elige la variante correcta y manda la receta al DSP |
| DSP simulado arrancado con ese flujo | salida = convolución NumPy a **−132 dB**; 3,3 % del DSP |
| Cab de Line 6 reemplazado por IR (412 Greenback 25), micrófonos 0, 3 y 7 | −131 a −132 dB frente a cada variante |
| Cab IR con una sola IR guardada una vez, micrófonos 0 y 5 | −132 dB |
| Cab no reemplazado en el firmware propio | salida idéntica bit a bit a la del firmware oficial |
| Variantes de mic: el pedal elige la de cada micrófono | 57 On/Off, 4038, 87: −132 a −135 dB |
| IR en vivo (2 tramas USB, 1152 palabras) | salida = nueva IR a **−133 dB** |
| Decimador / Ganancia en un bloque FX del preset | salida = `referencia.py` a −90 / −96 dB (límite: el motor evalúa las curvas con ~2⁻¹⁵ de precisión) |
| Con dos amplificadores | ambos caminos con IR, −130 dB cada uno |
| Cab de Line 6 sonando junto al cab IR | salida del cab de Line 6 idéntica bit a bit |
| Constructor JS vs Python | misma imagen byte a byte (incluido el remuestreo de WAV) |
| Comando 0x04 (casos límite: n = 0, n > 1100, envío aún no listo) | correcto; pila equilibrada |
| **Instalador** contra el código de actualización del propio pedal emulado (5717 mensajes) | flash final = `.phf` en las regiones 0 y 13; copia 2, L6TH y presets intactos; registro de regiones actualizado sin perder las demás; arranca la copia 1 |
| Instalador cortado a mitad del programa principal | el cargador arranca la copia 2 (respaldo) |
| Paquete con suma incorrecta | el pedal lo rechaza (estado `0xfffffffd`) y el instalador se detiene |
| Ida y vuelta: instalar el propio y luego el oficial | flash idéntica a la original salvo la zona temporal y el registro de regiones |

## Riesgos y límites conocidos

- Los efectos propios (Decimador, Ganancia) sólo se han probado en emulación; la convolución IR, también en el pedal.
- El instalador funcionó en una POD HD Desktop real; no se ha probado un corte de corriente o de USB a mitad de
  instalación en hardware (sí en emulación).
- La pantalla del pedal muestra los nombres de perilla del modelo donante, no los del efecto.
- Las ids de plantilla libres y las direcciones dependen de la versión de firmware: el constructor verifica que todo
  esté libre en **tu** `.phf` y se niega si algo no cuadra (también si el `.phf` ya era propio).
- Soporte USB de la POD HD Desktop (`0e41:4156`) en el editor: experimental, sólo para la carga de IR en vivo; la
  edición de presets del HD500 no está verificada en la Desktop.
