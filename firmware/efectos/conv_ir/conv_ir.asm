; ===== Bloque de convolución (IR) SIMD para el motor de bloques de la POD HD =====
; Misma interfaz que los bloques de Line 6:
;   B0/I0 = estado en DM    B8/I8 = coeficientes en PM    I1 = entrada (16)   I2 = salida (16)   RTS
; SIMD (MODE1.PEYEN): PEx suma los coeficientes pares y PEy los impares; cada lectura trae un par
; (dirección a -> R, a+1 -> S). Al final se suman las dos mitades.
; Estado en DM (B0):
;   +1 = N (coeficientes, PAR y >= 4; rellenar con un 0 si es impar)
;   +11 = dirección de los coeficientes (DM/PM, idealmente en otro bloque de RAM que el historial)
;   +2 .. +10 = copia de M2 M3 M4 M8 M12 I12 L3 L8 L12 (se restauran al salir: el código de Line 6
;              cuenta con que sus registros M/L no cambien entre llamadas)
;   +16 .. +16+N+15 = historial en orden temporal DESCENDENTE: buf[15-i] = x[n0+i] del bloque actual,
;                   buf[16+j] = x[n0-1-j] de bloques anteriores.  Tras cada bloque se desplaza 16.
; Coeficientes: h[0] .. h[N-1] en la dirección guardada en +11 (se leen por el bus PM)
; Modifica R0 R1 R4 R5 R6 R8 R9 R12, S0 S1 S4 S8 S12, I3 I8 (como los bloques de Line 6). Preserva M y L. Sale con SIMD apagado.
.org 0x93E00
convs_proceso:
    R0 = M2
    DM(0x00000002, I0) = R0
    R0 = M3
    DM(0x00000003, I0) = R0
    R0 = M4
    DM(0x00000004, I0) = R0
    R0 = M8
    DM(0x00000005, I0) = R0
    R0 = M12
    DM(0x00000006, I0) = R0
    R0 = I12
    DM(0x00000007, I0) = R0
    R0 = L3
    DM(0x00000008, I0) = R0
    R0 = L8
    DM(0x00000009, I0) = R0
    R0 = L12
    DM(0x0000000A, I0) = R0
    L3 = 0x00000000
    L8 = 0x00000000
    L12 = 0x00000000
    R5 = DM(0x00000001, I0)                ; N
    R9 = DM(0x0000000B, I0)                ; base de coeficientes
    R0 = I0
    R1 = 0x0000001F                        ; 16 + 15
    R0 = R0 + R1
    I3 = R0                                ; &buf[15]
    M2 = 0x00000001
    M3 = 0xFFFFFFFF
    M4 = 0x00000002
    M8 = 0x00000002
    ; --- copia las 16 muestras nuevas: x[n0+i] -> buf[15-i]
    LCNTR = 0x0010, DO (copia) UNTIL LCE
    R0 = DM(I1, M2)
copia: DM(I3, M3) = R0
    ; --- bucle de salidas: para la salida i, las lecturas empiezan en buf[15-i]
    R0 = I0
    R1 = 0x0000001F
    R0 = R0 + R1
    R6 = R0                                ; R6 = &buf[15-i], baja 1 por salida
    R1 = 0x00000001
    R5 = LSHIFT R5 BY -1           ; N/2 pares
    R5 = R5 - R1                           ; vueltas del bucle interno = N/2 - 1
    LCNTR = 0x0010, DO (salida) UNTIL LCE
    I3 = R6
    I8 = R9
    BIT SET MODE1 0x00200000               ; SIMD encendido
    NOP
    F12 = F12 - F12,  R0 = DM(I3, M4), R4 = PM(I8, M8)
    F8 = F8 - F8
    LCNTR = R5, DO (mac)
mac: F8 = F0 * F4,  F12 = F8 + F12,  R0 = DM(I3, M4), R4 = PM(I8, M8)
    F8 = F0 * F4,  F12 = F8 + F12
    F12 = F8 + F12
    BIT CLEAR MODE1 0x00200000             ; SIMD apagado
    NOP
    R1 = S12                               ; mitad de PEy
    F12 = F12 + F1
    DM(I2, M2) = R12
    R1 = 0x00000001
salida: R6 = R6 - R1
    ; --- desplaza el historial 16 posiciones, de atrás hacia adelante, de a pares (SIMD):
    ;     buf[k+16] = buf[k]; lee por DM (I3) y escribe por el bus PM (I12), 2 palabras por ciclo
    R5 = DM(0x00000001, I0)
    R0 = I0
    R1 = 0x0000000E
    R0 = R0 + R1
    R0 = R0 + R5                           ; &buf[N-2] = base+16+N-2
    I3 = R0
    R1 = 0x00000010
    R0 = R0 + R1
    I12 = R0                               ; &buf[N-2+16]
    M3 = 0xFFFFFFFE
    M12 = 0xFFFFFFFE
    R1 = 0x00000001
    R5 = LSHIFT R5 BY -1
    R5 = R5 - R1                           ; N/2 - 1
    BIT SET MODE1 0x00200000
    NOP
    R0 = DM(I3, M3)
    LCNTR = R5, DO (mueve)
mueve: R0 = DM(I3, M3), PM(I12, M12) = R0
    PM(I12, M12) = R0
    BIT CLEAR MODE1 0x00200000
    NOP
    R0 = DM(0x00000002, I0)
    M2 = R0
    R0 = DM(0x00000003, I0)
    M3 = R0
    R0 = DM(0x00000004, I0)
    M4 = R0
    R0 = DM(0x00000005, I0)
    M8 = R0
    R0 = DM(0x00000006, I0)
    M12 = R0
    R0 = DM(0x00000007, I0)
    I12 = R0
    R0 = DM(0x00000008, I0)
    L3 = R0
    R0 = DM(0x00000009, I0)
    L8 = R0
    R0 = DM(0x0000000A, I0)
    L12 = R0
    RTS

; Inicialización para pruebas: B0/I0 = estado, R5 = N (par), R4 = dirección de los coeficientes. Pone el historial a cero (N+16 posiciones). Modifica R0 R1 I3; preserva L3.
convs_init:
    DM(0x00000001, I0) = R5
    DM(0x0000000B, I0) = R4
    R0 = L3
    DM(0x00000008, I0) = R0                ; L3 puede venir con un buffer circular de Line 6
    L3 = 0x00000000
    R0 = I0
    R1 = 0x00000010
    R0 = R0 + R1
    I3 = R0
    R1 = 0x00000010
    R1 = R1 + R5
    R0 = R0 - R0
    LCNTR = R1, DO (cero)
cero: DM(I3, 0x01) = R0
    R0 = DM(0x00000008, I0)
    L3 = R0
    RTS

; ===================== Integración con el motor de modelos de Line 6 =====================
; Plantilla de MODELO 0x802 (libre):     [0x90671, conv_modelo, 0x9075B (ejecutor de subcadena), 0, 0, 0]
; Plantilla de SUB-BLOQUE 0x106 (libre): [conv_param, conv_inic, convs_proceso, N+32, 0, N]   (N = 384)
; Receta que manda el ARM a la posición del cab (mensaje tipo 5):
;   0x10000000 0x802                 -> modelo "IR propia"
;   0x20000400|k  h[k]   (k < N)     -> coeficiente k del sub-bloque 1 (lo escribe conv_param)

; Constructor del modelo: lo mismo que 0x907D6 con una tabla de un solo sub-bloque (0x106, entrada y
; salida de la posición), pero con la tabla en registros (no hay memoria de datos libre en el bloque 0).
conv_modelo:
    R0 = 0x00000001
    DM(I7, 0x01) = R0
    DM(I7, 0x01) = R1
    CALL (0x00090771)
    R0 = 0x00000106
    R1 = 0x00000000
    R2 = 0x00000000
    CALL (0x0009078A)
    R0 = R0 XOR R0,  R1 = DM(I7, -0x02)
    MODIFY (I0, 0x00000006)
    RTS

; Inicialización del sub-bloque: la llama el motor con I0 = estado (ya puesto a cero) y R8 = 1.0.
; Al volver, R0 = cuántos bloques de 1024 palabras de SDRAM necesita (el motor los reserva y limpia).
conv_inic:
    R0 = 0x00000180                        ; N = 384
    DM(0x00000001, I0) = R0
    ; Coeficientes en la memoria de la posición "2.ª parte del cab" del OTRO camino, que Line 6 nunca usa
    ; (posiciones 0x22/0x43/0x9F y 0x7C solo reciben 'reiniciar' y 'quitar'): historial y coeficientes
    ; quedan en bloques de RAM distintos y los dos amplificadores pueden tener IR a la vez.
    ;   camino A (estado en el bloque 3) -> coeficientes en 0xC18B8 (posición 0x7C, bloque 2, 385 palabras)
    ;   camino B (estado en el bloque 2) -> coeficientes en 0xE0415 (posición 0x22, bloque 3, 385 palabras)
    R0 = I0
    R1 = 0x000E0000
    R2 = R0 - R1                           ; ¿estado por debajo del bloque 3?
    R0 = 0x000C18B8
    R1 = 0x000E0415
    IF LT, R0 = R1
    DM(0x0000000B, I0) = R0
    R0 = R0 XOR R0                         ; R0 al volver = bloques de 1K de SDRAM que pide (0 = ninguno)
    RTS

; Parámetro del sub-bloque: I0 = estado, R1 = índice k, R0 = valor -> h[k]. Mismos registros que los
; de Line 6 (0x90B07: R2 y M0); R3 se guarda en la pila (I7).
conv_param:
    DM(I7, 0x01) = R3
    R2 = DM(0x00000001, I0)
    R2 = R1 - R2
    IF GE, JUMP (fuera)
    R2 = DM(0x0000000B, I0)
    R2 = R2 + R1
    R3 = I0
    R2 = R2 - R3
    M0 = R2
    DM(M0, I0) = R0
fuera: R3 = DM(0xFFFFFFFF, I7)
    MODIFY (I7, 0xFFFFFFFF)
    RTS
