; ===== Ganancia limpia =====
; Plantilla de MODELO 0x80b    = [0x90671, ganancia_modelo, 0x9075B, 0, 0, 0]
; Plantilla de SUB-BLOQUE 0x109 = [ganancia_param, ganancia_inic, ganancia_proceso, 8, 0, 2]
; Parámetros: 1 = ganancia, 2 = mezcla (0 = seco, 1 = efecto). Estado (DM, I0): +1 ganancia, +2 mezcla.
; Contrato: proceso con I0 = estado, I1 = entrada, I2 = salida (16 muestras). Guardar/restaurar los L y M que se toquen.
.org 0x93ED0
ganancia_proceso:
    R0 = L1
    DM(0x00000006, I0) = R0
    R0 = L2
    DM(0x00000007, I0) = R0
    L1 = 0x00000000
    L2 = 0x00000000
    R4 = DM(0x00000001, I0)                ; ganancia
    R5 = DM(0x00000002, I0)                ; mezcla
    R14 = 0x3F800000
    F6 = F14 - F5                          ; 1 - mezcla
    F4 = F4 * F5                           ; ganancia * mezcla
    F4 = F4 + F6                           ; y = x * (ganancia*mezcla + 1 - mezcla)
    LCNTR = 0x0010, DO (ganancia_fin) UNTIL LCE
    R0 = DM(I1, 0x01)
    F7 = F0 * F4
ganancia_fin: DM(I2, 0x01) = R7
    R0 = DM(0x00000006, I0)
    L1 = R0
    R0 = DM(0x00000007, I0)
    L2 = R0
    RTS

ganancia_param:
    M0 = R1
    DM(M0, I0) = R0
    RTS

ganancia_inic:
    R0 = 0x3F800000
    DM(0x00000001, I0) = R0
    DM(0x00000002, I0) = R0
    R0 = R0 XOR R0
    RTS

ganancia_modelo:
    R0 = 0x00000001
    DM(I7, 0x01) = R0
    DM(I7, 0x01) = R1
    CALL (0x00090771)
    R0 = 0x00000109
    R1 = 0x00000000
    R2 = 0x00000000
    CALL (0x0009078A)
    R0 = R0 XOR R0,  R1 = DM(I7, -0x02)
    MODIFY (I0, 0x00000006)
    RTS
