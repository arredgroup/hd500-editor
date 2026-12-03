import sharcasm as S
for pc,t in [(0x90100,'NOP'),(0x90100,'R0 = 0x0000000E'),(0x901ef,'CALL (0x00090873)'),
             (0x90100,'F0 = F1 * F2'),(0x90100,'R0 = R0 OR R1,  R9 = DM(I2, M1), R0 = PM(I8, M8)'),
             (0x9050a,'LCNTR = 0x1388, DO (0x000901FB) UNTIL LCE')]:
    op=S.assemble_one(t,pc); print(hex(op), S.oracle(pc,op)==t, t)
