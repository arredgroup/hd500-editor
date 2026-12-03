# SDK de efectos para el DSP de la POD HD (ADSP-21369)

Herramientas para escribir, ensamblar, probar y empaquetar efectos que el [firmware propio](../docs/firmware-propio.md)
carga en el DSP. Todo funciona sin hardware y sin datos de Line 6, salvo la prueba de punta a punta.

```
firmware/
  sdk/sharcasm/     ensamblador SHARC (Python) validado bit a bit contra el desensamblador (MAME, BSD-3)
  sdk/sharcsim/     simulador del 21369 (intérprete de MAME + SIMD, registros 2136x, mapa de memoria estricto)
  efectos/<id>/     un efecto: <id>.asm, efecto.json, <id>.bin (generado), referencia.py
  herramientas/     nuevo_efecto.py, empaquetar.py, probar_efecto.py, fwbuild.py (constructor de referencia), ...
  pruebas/e2e.py    prueba de punta a punta con tu .phf y un volcado de tu flash
```

Requisitos: Python 3 con `numpy` (y `scipy` para leer WAV en la referencia), un compilador de C++ y, para la prueba de
punta a punta, `unicorn`. Una vez: `sh firmware/sdk/compilar.sh`.

## Crear un efecto en 4 pasos

```sh
cd firmware/herramientas
python3 nuevo_efecto.py mi_fx "Mi efecto"      # esqueleto: ids libres, dirección de código, perillas de ejemplo
$EDITOR ../efectos/mi_fx/mi_fx.asm ../efectos/mi_fx/referencia.py
python3 empaquetar.py ../efectos/mi_fx         # ensambla y completa "codigo" y "simbolos" en efecto.json
python3 probar_efecto.py ../efectos/mi_fx      # simulador vs referencia.py, % del DSP, conflictos de memoria
```

El editor lista automáticamente todo lo que haya en `firmware/efectos/` en **Archivo ▸ Custom firmware**.

## Contrato de un efecto

El motor de modelos de Line 6 maneja cada efecto con dos plantillas de 6 palabras (en `efecto.json`, con `@símbolo`
para las direcciones del código):

- **Modelo** `[0x90671, constructor, 0x9075B, 0, 0, 0]`: el constructor encadena los sub-bloques (copia el de los
  ejemplos: llama a `0x90771`, luego `0x9078A` con R0 = id del sub-bloque).
- **Sub-bloque** `[parámetro, inicialización, proceso, palabras de estado, palabras PM, nº de parámetros]`:
  - `inic`: I0 = estado (ya a cero), R8 = 1.0. Devuelve **R0 = 0** (si no, el motor reserva R0 bloques de 1K de SDRAM).
  - `param`: I0 = estado, R1 = índice del parámetro (1…), R0 = valor (coma flotante).
  - `proceso`: I0 = estado, I1 = entrada, I2 = salida, **16 muestras** por llamada a 48 kHz. Guarda y restaura los
    registros L/M que toques (Line 6 deja buffers circulares activos) y no toques I7 (pila).

Presupuesto: 333 MHz / 3000 bloques por segundo ≈ **111 000 instrucciones por bloque**; el pedal ya usa buena parte
con sus modelos. Todos los efectos propios comparten **0x93E00–0x93FFF (512 instrucciones)**; `empaquetar.py` y el
constructor rechazan solapamientos.

### Perillas

`modelo_l6td` define el modelo que ve el pedal: id nuevo, nombre, **donante** (un modelo de Line 6 cuya descripción se
copia: el pedal mostrará sus nombres de perilla y rangos) y `controles`: cada perilla (`control` = índice en el
donante) mueve un parámetro del sub-bloque a través de una curva de 9 puntos (valor del parámetro con la perilla en
0, 1/8, …, 1).

### Memoria

| Zona | Uso |
|---|---|
| PM `0x90000–0x93DF2` | código de Line 6 (no tocar) |
| PM `0x93E00–0x93FFF` | código propio (512 instrucciones) |
| bloque 1 `0xB8000–0xBDFFF` | estados de los efectos (863 palabras por posición FX) |
| bloque 2/3 `0xC0000–0xC1FFF`, `0xE0000–0xE1FFF` | colas SPI, cabs y sus posiciones compañeras |
| SDRAM `0x200000–0x5FFFFF` | tablas del motor, retardos |

El simulador en modo estricto (`sim_set_strict(1)`) falla ante accesos fuera del mapa real del chip y cuenta los
conflictos de bloque (dos accesos al mismo bloque en una instrucción cuestan un ciclo más en el chip).

## Herramientas

| | |
|---|---|
| `nuevo_efecto.py` | esqueleto de efecto con ids libres del firmware 2.62 |
| `empaquetar.py` | ensambla (cada instrucción se valida contra el desensamblador) y rellena `efecto.json` |
| `probar_efecto.py` | banco del sub-bloque en el simulador frente a `referencia.py` |
| `fwbuild.py` | constructor de referencia en Python (el editor usa `core/firmware/*.mjs`; ambos dan la misma imagen) |
| `dsp_flujo.py`, `parche_arm.py` | bloques extra del arranque del DSP y parche ARM (código Thumb en `arm_thumb.json`) |
| `probar_paso.py` | prueba del comando USB 0x04 en el ARM emulado |
| `sharc_ldr.py` | lista los bloques del programa DSP de una copia ARM |
| `pruebas/e2e.py` | bootloader + ARM + DSP emulados con tu `.phf` y tu volcado de flash |
| `pruebas/emular_instalacion.py` | el instalador del editor contra el modo actualización del propio pedal emulado (flash NOR incluida) |
