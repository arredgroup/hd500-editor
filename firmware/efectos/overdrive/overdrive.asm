; ===== Motor de overdrive (lo usan los modelos "Centavo" y "Obsesivo") =====
; Plantilla de MODELO 0x811     = [0x90671, od_modelo, 0x9075B, 0, 0, 0]
; Plantilla de SUB-BLOQUE 0x10D = [od_param, od_inic, od_proceso, 48, 0, 9]
; Cadena por muestra (48 kHz):
;   h  = a*(h + x - x1)                      paso alto de entrada (Bass)            p1 = a
;   u  = g*h + b                             ganancia (Drive) y asimetría            p2 = g, p3 = b
;   y  = recorte cúbico suave con antialiasing de 1er orden (ADAA):
;        F(u) = uc^2/2 - uc^4/12 + 2/3*(|u|-|uc|), uc = u recortado a [-1,1]
;        y = (F(u)-F(u1))/(u-u1)   o, si |u-u1| < 1e-3, f(m) = mc - mc^3/3 con m = (u+u1)/2
;   y *= k                                   compensación de nivel                   p9 = k
;   lp += c*(y - lp);  z = lp + t*(y - lp)   tono: paso bajo + inclinación (Treble)  p5 = c, p4 = t
;   o  = db*z + cb*x                         mezcla saturada / limpia (Klon)         p7 = db, p6 = cb
;   e  = o - o1 + 0.995*e                    bloqueo de continua
;   salida = nivel*e                         (Output)                                p8 = nivel
; Estado (DM, I0): +1..+9 parámetros; +16 h, +17 x1, +18 u1, +19 F(u1), +20 lp, +21 o1, +22 e, +23 |d|,
;   +24/+25 copia de L1/L2; constantes: +32 1.0, +33 0.5, +34 1/12, +35 2/3, +36 1/3, +37 1e-3, +38 0.995, +39 2.0
.org 0x93EA0
od_proceso:
    R0 = L1
    DM(0x00000018, I0) = R0
    R0 = L2
    DM(0x00000019, I0) = R0
    L1 = 0x00000000
    L2 = 0x00000000
    R4 = DM(0x00000001, I0)                ; a
    R5 = DM(0x00000002, I0)                ; g
    R6 = DM(0x00000003, I0)                ; b
    R1 = DM(0x00000010, I0)                ; h
    R2 = DM(0x00000012, I0)                ; u1
    R3 = DM(0x00000013, I0)                ; F(u1)
    R8 = DM(0x00000014, I0)                ; lp
    LCNTR = 0x0010, DO (od_fin) UNTIL LCE
    R0 = DM(I1, 0x01)                      ; x
    R7 = DM(0x00000011, I0)                ; x1
    F1 = F1 + F0
    F1 = F1 - F7
    F1 = F1 * F4                           ; h = a*(h + x - x1)
    DM(0x00000011, I0) = R0                ; x1 = x
    F9 = F1 * F5                           ; g*h
    F9 = F9 + F6                           ; u
    R14 = DM(0x00000020, I0)               ; 1.0
    F10 = CLIP F9 BY F14                   ; uc
    F11 = F10 * F10                        ; uc^2
    F12 = F11 * F11                        ; uc^4
    R13 = DM(0x00000022, I0)               ; 1/12
    F12 = F12 * F13
    R13 = DM(0x00000021, I0)               ; 0.5
    F11 = F11 * F13
    F11 = F11 - F12                        ; uc^2/2 - uc^4/12
    F12 = F9 COPYSIGN F14                  ; |u|   (F14 = 1.0)
    F13 = F10 COPYSIGN F14                 ; |uc|
    F12 = F12 - F13                        ; |u| - |uc|
    R13 = DM(0x00000023, I0)               ; 2/3
    F12 = F12 * F13
    F11 = F11 + F12                        ; F(u)
    F12 = F9 - F2                          ; d = u - u1
    F13 = F12 COPYSIGN F14                 ; |d|
    DM(0x00000017, I0) = R13
    R15 = DM(0x00000025, I0)               ; eps
    F13 = F13 - F15                        ; |d| - eps  (>= 0: se divide)
    IF LT, R12 = R14                       ; d pequeño: divisor 1.0 (resultado descartado)
    F15 = RECIPS F12                       ; 1/d aproximado
    R13 = DM(0x00000027, I0)               ; 2.0
    F14 = F12 * F15
    F14 = F13 - F14
    F15 = F15 * F14                        ; Newton 1
    F14 = F12 * F15
    F14 = F13 - F14
    F15 = F15 * F14                        ; Newton 2
    F14 = F11 - F3                         ; F(u) - F(u1)
    F14 = F14 * F15                        ; y (ADAA)
    R12 = DM(0x00000017, I0)               ; |d| (para la condición)
    R15 = DM(0x00000025, I0)
    F12 = F12 - F15
    IF GE, JUMP (od_tono)
    F12 = F9 + F2                          ; m = (u + u1)/2
    R13 = DM(0x00000021, I0)
    F12 = F12 * F13
    R13 = DM(0x00000020, I0)
    F12 = CLIP F12 BY F13                  ; mc
    F14 = F12 * F12
    F14 = F14 * F12                        ; mc^3
    R13 = DM(0x00000024, I0)               ; 1/3
    F14 = F14 * F13
    F14 = F12 - F14                        ; f(m)
od_tono:
    R2 = R9                                ; u1 = u
    R3 = R11                               ; F(u1) = F(u)
    R13 = DM(0x00000009, I0)               ; k
    F14 = F14 * F13
    R10 = DM(0x00000005, I0)               ; c
    F12 = F14 - F8
    F12 = F12 * F10
    F8 = F8 + F12                          ; lp
    F12 = F14 - F8
    R11 = DM(0x00000004, I0)               ; t
    F12 = F12 * F11
    F12 = F12 + F8                         ; z
    R13 = DM(0x00000007, I0)               ; db
    F12 = F12 * F13
    R13 = DM(0x00000006, I0)               ; cb
    F13 = F0 * F13
    F12 = F12 + F13                        ; o
    R13 = DM(0x00000015, I0)               ; o1
    DM(0x00000015, I0) = R12
    F12 = F12 - F13                        ; o - o1
    R13 = DM(0x00000016, I0)               ; e
    R15 = DM(0x00000026, I0)               ; 0.995
    F13 = F13 * F15
    F12 = F12 + F13                        ; e
    DM(0x00000016, I0) = R12
    R13 = DM(0x00000008, I0)               ; nivel
    F12 = F12 * F13
od_fin: DM(I2, 0x01) = R12
    DM(0x00000010, I0) = R1
    DM(0x00000012, I0) = R2
    DM(0x00000013, I0) = R3
    DM(0x00000014, I0) = R8
    R0 = DM(0x00000018, I0)
    L1 = R0
    R0 = DM(0x00000019, I0)
    L2 = R0
    RTS

; Parámetro: I0 = estado, R1 = índice (1..9), R0 = valor
od_param:
    M0 = R1
    DM(M0, I0) = R0
    RTS

; Inicialización (estado ya a cero): valores neutros y constantes. R0 = 0: no pide SDRAM.
od_inic:
    R0 = 0x3F800000                        ; 1.0
    DM(0x00000001, I0) = R0                ; a
    DM(0x00000002, I0) = R0                ; g
    DM(0x00000005, I0) = R0                ; c
    DM(0x00000004, I0) = R0                ; t
    DM(0x00000007, I0) = R0                ; db
    DM(0x00000008, I0) = R0                ; nivel
    DM(0x00000009, I0) = R0                ; k
    DM(0x00000020, I0) = R0
    R0 = 0x3F000000
    DM(0x00000021, I0) = R0                ; 0.5
    R0 = 0x3DAAAAAB
    DM(0x00000022, I0) = R0                ; 1/12
    R0 = 0x3F2AAAAB
    DM(0x00000023, I0) = R0                ; 2/3
    R0 = 0x3EAAAAAB
    DM(0x00000024, I0) = R0                ; 1/3
    R0 = 0x3A83126F
    DM(0x00000025, I0) = R0                ; 1e-3
    R0 = 0x3F7EB852
    DM(0x00000026, I0) = R0                ; 0.995
    R0 = 0x40000000
    DM(0x00000027, I0) = R0                ; 2.0
    R0 = R0 XOR R0
    RTS

; Constructor del modelo: un solo sub-bloque 0x10D.
od_modelo:
    R0 = 0x00000001
    DM(I7, 0x01) = R0
    DM(I7, 0x01) = R1
    CALL (0x00090771)
    R0 = 0x0000010D
    R1 = 0x00000000
    R2 = 0x00000000
    CALL (0x0009078A)
    R0 = R0 XOR R0,  R1 = DM(I7, -0x02)
    MODIFY (I0, 0x00000006)
    RTS
