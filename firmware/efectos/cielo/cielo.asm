; ===== Reverb "Cielo" (inspirada en las reverbs moduladas de un BigSky) =====
; Plantilla de MODELO 0x815     = [0x90671, ci_modelo, 0x9075B, 0, 0, 0]
; Plantilla de SUB-BLOQUE 0x10F = [ci_param, ci_inic, ci_proceso, 72, 0, 8]
; Memoria: un anillo de 32768 palabras en la SDRAM que entrega el motor de Line 6 (32 bloques de 1K: ci_inic
;   devuelve R0 = 32 y lee el primer bloque en DM(0xA, I1), como los sub-bloques de reverb de Line 6).
;   Direccionamiento con máscara: dir = base + ((p + desplazamiento) AND 0x7FFF); p baja 1 por muestra.
; Cadena por muestra (48 kHz):
;   predelay (segmento 0, hasta 9600 muestras = 200 ms)                                  p2 = pd (muestras)
;   4 difusores pasa-todo en serie: d = z^-L; w = u + k*d; u = d - k*w                   p4 = k
;   FDN de 4 líneas con lectura modulada (interpolación lineal, LFO de cuadratura "magic circle", una fase
;   distinta por línea), amortiguación de agudos lp += c*(y - lp), mezcla de Hadamard 4x4 y realimentación
;   v_i = u + g*h_i                                                                      p1 = g (incluye 1/2)
;                                                                                         p3 = c, p7 = profundidad, p8 = velocidad
;   salida = wet*h3 + dry*x                                                              p5 = wet, p6 = dry
; Estado (DM, I0): +1..+8 parámetros; +0xA base del anillo; +0xB p; +0x10 sen; +0x11 cos; +0x14 pd entero;
;   +0x18, +0x1E, +0x24, +0x2A difusores [escritura, lectura]; +0x30, +0x36, +0x3C, +0x42 líneas
;   [escritura, lectura entera, fracción, lp, lectura base, v].
; Registros: modifica R0-R15, I3 y L1 L2 L3 (los pone a 0, como hacen los bloques de Line 6). Preserva M.
.org 0x93F30
ci_proceso:
    L1 = 0x00000000
    L2 = 0x00000000
    L3 = 0x00000000
    R15 = 0x00007FFF                       ; máscara del anillo
    R14 = DM(0x0000000A, I0)               ; base
    R13 = DM(0x0000000B, I0)               ; p
    R12 = 0x00000001
    R4 = DM(0x00000002, I0)                ; pd (muestras, coma flotante)
    R4 = TRUNC F4
    DM(0x00000014, I0) = R4
    R11 = DM(0x00000004, I0)               ; k
    R10 = DM(0x00000003, I0)               ; c
    ; LFO (una vez por bloque): sen += e*cos; cos -= e*sen
    R4 = DM(0x00000010, I0)
    R5 = DM(0x00000011, I0)
    R6 = DM(0x00000008, I0)
    F7 = F5 * F6
    F4 = F4 + F7
    F7 = F4 * F6
    F5 = F5 - F7
    DM(0x00000010, I0) = R4
    DM(0x00000011, I0) = R5
    ; desplazamiento de lectura de cada línea: base + prof*(1 + fase); fases sen, cos, -sen, -cos
    R6 = DM(0x00000007, I0)
    MODIFY (I0, 0x00000030)
    LCNTR = 0x0004, DO (ci_lfo) UNTIL LCE
    F7 = F4 * F6
    F7 = F7 + F6
    R8 = DM(0x00000004, I0)
    F8 = FLOAT R8
    F7 = F7 + F8
    R8 = TRUNC F7
    DM(0x00000001, I0) = R8
    F8 = FLOAT R8
    F7 = F7 - F8
    DM(0x00000002, I0) = R7
    F8 = PASS F4
    F4 = PASS F5
    F5 = -F8
ci_lfo: MODIFY (I0, 0x00000006)
    MODIFY (I0, 0xFFFFFFB8)
    LCNTR = 0x0010, DO (ci_fin) UNTIL LCE
    R0 = DM(I1, 0x01)                      ; x
    R3 = R13 + R14
    I3 = R3
    DM(0x00000000, I3) = R0                ; predelay: escribe x
    R3 = DM(0x00000014, I0)
    R3 = R3 + R13
    R3 = R3 AND R15
    R3 = R3 + R14
    I3 = R3
    R1 = DM(0x00000000, I3)                ; u = x retrasada
    MODIFY (I0, 0x00000018)
    LCNTR = 0x0004, DO (ci_ap) UNTIL LCE
    R3 = DM(0x00000001, I0)
    R3 = R3 + R13
    R3 = R3 AND R15
    R3 = R3 + R14
    I3 = R3
    R4 = DM(0x00000000, I3)                ; d
    F5 = F4 * F11
    F5 = F5 + F1                           ; w = u + k*d
    R3 = DM(0x00000000, I0)
    R3 = R3 + R13
    R3 = R3 AND R15
    R3 = R3 + R14
    I3 = R3
    DM(0x00000000, I3) = R5
    F6 = F5 * F11
    F1 = F4 - F6                           ; u = d - k*w
ci_ap: MODIFY (I0, 0x00000006)
    LCNTR = 0x0004, DO (ci_lin) UNTIL LCE
    R2 = DM(0x00000001, I0)
    R2 = R2 + R13
    R2 = R2 AND R15
    R3 = R2 + R14
    I3 = R3
    R4 = DM(0x00000000, I3)                ; muestra n
    R2 = R2 + R12
    R2 = R2 AND R15
    R3 = R2 + R14
    I3 = R3
    R5 = DM(0x00000000, I3)                ; muestra n+1
    F5 = F5 - F4
    R6 = DM(0x00000002, I0)                ; fracción
    F5 = F5 * F6
    F4 = F4 + F5                           ; y
    R6 = DM(0x00000003, I0)                ; lp
    F4 = F4 - F6
    F4 = F4 * F10
    F6 = F6 + F4
    DM(0x00000003, I0) = R6
ci_lin: MODIFY (I0, 0x00000006)
    MODIFY (I0, 0xFFFFFFB8)
    R4 = DM(0x00000033, I0)
    R5 = DM(0x00000039, I0)
    R6 = DM(0x0000003F, I0)
    R7 = DM(0x00000045, I0)
    F8 = F4 + F5,   F9 = F4 - F5
    F2 = F6 + F7,   F3 = F6 - F7
    F4 = F8 + F2,   F6 = F8 - F2           ; h0, h2
    F5 = F9 + F3,   F7 = F9 - F3           ; h1, h3
    R8 = DM(0x00000005, I0)                ; wet
    F8 = F7 * F8
    R9 = DM(0x00000006, I0)                ; dry
    F9 = F0 * F9
    F8 = F8 + F9
    DM(I2, 0x01) = R8
    R8 = DM(0x00000001, I0)                ; g
    F4 = F4 * F8
    F4 = F4 + F1
    DM(0x00000035, I0) = R4
    F5 = F5 * F8
    F5 = F5 + F1
    DM(0x0000003B, I0) = R5
    F6 = F6 * F8
    F6 = F6 + F1
    DM(0x00000041, I0) = R6
    F7 = F7 * F8
    F7 = F7 + F1
    DM(0x00000047, I0) = R7
    MODIFY (I0, 0x00000030)
    LCNTR = 0x0004, DO (ci_esc) UNTIL LCE
    R3 = DM(0x00000000, I0)
    R3 = R3 + R13
    R3 = R3 AND R15
    R3 = R3 + R14
    I3 = R3
    R4 = DM(0x00000005, I0)
    DM(0x00000000, I3) = R4
ci_esc: MODIFY (I0, 0x00000006)
    MODIFY (I0, 0xFFFFFFB8)
    R13 = R13 - R12
ci_fin: R13 = R13 AND R15
    DM(0x0000000B, I0) = R13
    RTS

; Parámetro: I0 = estado, R1 = índice (1..8), R0 = valor
ci_param:
    M0 = R1
    DM(M0, I0) = R0
    RTS

; Inicialización (estado a cero). I1 = registro de la instancia: DM(0xA, I1) = primer bloque de SDRAM libre.
ci_inic:
    R0 = DM(0x0000000A, I1)
    R0 = LSHIFT R0 BY 10
    DM(0x0000000A, I0) = R0
    L3 = 0x00000000
    I3 = R0
    R1 = R1 XOR R1
    LCNTR = 0x8000, DO (ci_cero) UNTIL LCE
ci_cero: DM(I3, 0x01) = R1                 ; el anillo empieza en silencio
    R0 = 0x3F800000
    DM(0x00000011, I0) = R0                ; cos = 1
    R0 = 0x000025A0                        ; tras el predelay (9600 + 32)
    R2 = 0x00000020                        ; margen entre segmentos
    MODIFY (I0, 0x00000018)
    R1 = 0x000000F1
    CALL (ci_seg)
    R1 = 0x000001A5
    CALL (ci_seg)
    R1 = 0x00000265
    CALL (ci_seg)
    R1 = 0x00000377
    CALL (ci_seg)
    R1 = 0x00000977
    CALL (ci_seg)
    R1 = 0x00000B3F
    CALL (ci_seg)
    R1 = 0x00000D4F
    CALL (ci_seg)
    R1 = 0x00000FBB
    CALL (ci_seg)
    MODIFY (I0, 0xFFFFFFB8)
    R0 = 0x00000020                        ; 32 bloques de 1K
    RTS
; Segmento de longitud R1 desde R0: [escritura, lectura] (+ lectura base en +4); avanza R0 e I0.
ci_seg:
    DM(0x00000000, I0) = R0
    R0 = R0 + R1
    DM(0x00000001, I0) = R0
    DM(0x00000004, I0) = R0
    R0 = R0 + R2
    MODIFY (I0, 0x00000006)
    RTS

; Constructor del modelo: un solo sub-bloque 0x10F.
ci_modelo:
    R0 = 0x00000001
    DM(I7, 0x01) = R0
    DM(I7, 0x01) = R1
    CALL (0x00090771)
    R0 = 0x0000010F
    R1 = 0x00000000
    R2 = 0x00000000
    CALL (0x0009078A)
    R0 = R0 XOR R0,  R1 = DM(I7, -0x02)
    MODIFY (I0, 0x00000006)
    RTS
