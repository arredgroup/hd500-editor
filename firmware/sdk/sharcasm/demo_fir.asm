; Demostración del ensamblador: núcleo FIR de 512 coeficientes en punto flotante (una muestra).
; Aún NO integrado al motor de Line 6: prueba que el ensamblado y las validaciones funcionan.
;   I0/M1 (DAG1): historial de muestras en DM, paso 1      I8/M9 (DAG2): coeficientes en PM, paso 1
;   Resultado en F12. Patrón clásico SHARC: multiplicar y sumar en paralelo con dos lecturas por ciclo.
.org 0x93E00
fir512:
    F12 = F12 - F12                                       ; acumulador = 0
    F8 = F8 - F8,  R0 = DM(I0, M1), R4 = PM(I8, M9)       ; producto = 0, primera muestra y coeficiente
    LCNTR = 0x01FF, DO (fin) UNTIL LCE                    ; 511 vueltas
fin: F8 = F0 * F4,  F12 = F8 + F12,  R0 = DM(I0, M1), R4 = PM(I8, M9)   ; última (y única) instr. del bucle
    F8 = F0 * F4,  F12 = F8 + F12                         ; producto 512
    F12 = F8 + F12                                        ; suma final
    RTS
