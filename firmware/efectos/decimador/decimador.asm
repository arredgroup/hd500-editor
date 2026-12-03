; ===== Efecto nuevo de ejemplo: "Decimador" (reductor de frecuencia de muestreo, sonido lo-fi) =====
; Plantilla de MODELO 0x806 (libre)  = [0x90671, dec_modelo, 0x9075B, 0, 0, 0]
; Plantilla de SUB-BLOQUE 0x108 (libre) = [dec_param, dec_inic, dec_proceso, 10, 0, 2]
; Parámetros del sub-bloque (los mueven las curvas de la receta a partir de las perillas):
;   1 = paso (1/R: cada R muestras se toma una nueva y se mantiene)    2 = mezcla (0 = seco, 1 = efecto)
; Estado (DM, B0): +0 acumulador de fase, +1 paso, +2 mezcla, +3 muestra retenida, +8/+9 copia de L1/L2
; Por muestra: fase += paso; si fase >= 1: fase -= 1 y se retiene x. y = retenida*mezcla + x*(1-mezcla)
.org 0x93EA0
dec_proceso:
    R0 = L1
    DM(0x00000008, I0) = R0
    R0 = L2
    DM(0x00000009, I0) = R0
    L1 = 0x00000000
    L2 = 0x00000000
    R1 = DM(0x00000000, I0)                ; fase
    R4 = DM(0x00000001, I0)                ; paso
    R5 = DM(0x00000002, I0)                ; mezcla
    R2 = DM(0x00000003, I0)                ; retenida
    R14 = 0x3F800000                       ; 1.0
    F6 = F14 - F5                          ; 1 - mezcla
    LCNTR = 0x0010, DO (dec_fin) UNTIL LCE
    R0 = DM(I1, 0x01)
    F1 = F1 + F4
    F3 = F1 - F14
    IF GE, R1 = R3
    IF GE, R2 = R0
    F7 = F2 * F5
    F8 = F0 * F6
    F7 = F7 + F8
dec_fin: DM(I2, 0x01) = R7
    DM(0x00000000, I0) = R1
    DM(0x00000003, I0) = R2
    R0 = DM(0x00000008, I0)
    L1 = R0
    R0 = DM(0x00000009, I0)
    L2 = R0
    RTS

; Parámetro: I0 = estado, R1 = índice (1 o 2), R0 = valor -> estado[índice]
dec_param:
    M0 = R1
    DM(M0, I0) = R0
    RTS

; Inicialización: paso = 1 (sin reducir), mezcla = 1. Al volver R0 = 0 (no pide SDRAM).
dec_inic:
    R0 = 0x3F800000
    DM(0x00000001, I0) = R0
    DM(0x00000002, I0) = R0
    R0 = R0 XOR R0
    RTS

; Constructor del modelo: un solo sub-bloque 0x108 con la entrada y salida de la posición.
dec_modelo:
    R0 = 0x00000001
    DM(I7, 0x01) = R0
    DM(I7, 0x01) = R1
    CALL (0x00090771)
    R0 = 0x00000108
    R1 = 0x00000000
    R2 = 0x00000000
    CALL (0x0009078A)
    R0 = R0 XOR R0,  R1 = DM(I7, -0x02)
    MODIFY (I0, 0x00000006)
    RTS
