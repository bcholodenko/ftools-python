# New code for the "hill" patch in controller_patch.py: Hill Descent Control and
# Off Road Mode messages. PowerPC VLE, runs at 0x4C428, exactly 288 bytes.
#
#   powerpc-linux-gnu-as -mvle -mregnames -mbig --defsym TABLE_ABS=0x4c528 -o hd.o hill_descent.s
#   powerpc-linux-gnu-ld -EB --section-start=.text=0x4c428 --defsym get_mode=0x4cd1e \
#       --defsym setrec=0x5c6cc --defsym old_reset=0x42860 -e 0x4c428 -o hd.elf hd.o
#   powerpc-linux-gnu-objcopy -O binary -j .text hd.elf hd.bin
#
# table: one word per Hill Descent state, one 4-bit entry per previous state
# (lowest first). 0 = no message, n = message bit n-1, 15 = keep the last one.
 .set IGN,-0x6d30
 .set BUSY,-0x6e63
 .set UNITS,-0x78f4
 .set PREV,-0x6e52
 .set CODE,-0x6e51

start:
 se_mflr r0
 e_stwu r1,-0x10(r1)
 se_stw r0,0x14(r1)
 se_stw r31,0xc(r1)
 se_li r3,0
 e_bl get_mode
 se_li r31,0
 se_cmpi r3,0
 se_bne 1f
 e_lbz r0,IGN(r13)
 se_cmpli r0,4
 se_beq 2f
 se_cmpli r0,8
 se_bne 1f
2: se_li r31,1
1: e_lis r7,0x4000
 e_lbz r6,0x72f0(r7)
 se_li r4,0
 se_cmpi r31,0
 se_beq hdone
 e_lbz r0,BUSY(r13)
 se_cmpi r0,0
 se_bne hdone
 e_lhz r0,0x72dc(r7)
 se_cmpi r0,0
 se_bne hdone
 e_lis r3,5
 se_mr r0,r6
 se_slwi r0,2
 se_add r3,r0
 e_lwz r4,TABLE_ABS-0x50000(r3)
 e_lbz r5,PREV(r13)
 se_slwi r5,2
 se_srw r4,r5
 e_rlwinm r4,r4,0,28,31
 se_cmpli r4,15
 se_bne 4f
 e_lbz r4,CODE(r13)
 se_b hdone
4: se_cmpi r6,3
 se_bne hdone
 e_lbz r0,UNITS(r13)
 se_cmpi r0,0
 se_bne hdone
 se_subi r4,1
hdone:
 e_stb r4,CODE(r13)
 e_stb r6,PREV(r13)
 e_lbz r5,-0x6e48(r13)
 e_lbz r6,-0x6e4b(r13)
 se_bclri r5,30
 se_bclri r6,28
 se_cmpi r4,10
 se_bne 5f
 se_bseti r5,30
 se_bseti r6,28
5: e_stb r5,-0x6e48(r13)
 e_stb r6,-0x6e4b(r13)
 se_li r0,1
 se_slw r0,r4
 se_srwi r0,1
 se_mr r4,r0
 e_lis r3,9
 e_add16i r3,r3,(0x8abd8+0x16bc)-0x90000
 e_bl setrec
 se_li r4,0
 se_cmpi r31,0
 se_beq odone
 e_lis r7,0x4000
 e_lbz r0,0x7191(r7)
 se_cmpi r0,0
 se_bne odone
 e_lbz r0,0x71a2(r7)
 se_li r4,2
 se_cmpli r0,14
 se_beq odone
 se_li r4,4
 se_cmpli r0,15
 se_beq odone
 se_li r4,0
 se_cmpli r0,17
 se_bne odone
 se_li r4,8
 e_lbz r0,UNITS(r13)
 se_cmpi r0,0
 se_bne odone
 se_li r4,1
odone:
 e_lis r3,9
 e_add16i r3,r3,(0x8abd8+0x258c)-0x90000
 se_lwz r0,0x14(r1)
 se_lwz r31,0xc(r1)
 se_mtlr r0
 se_addi r1,0x10
 e_b setrec
reset:
 se_li r0,0
 e_sth r0,PREV(r13)
 e_b old_reset
 .balign 4
table:
 .long 0x0333030f,0xbbbbbbbb,0x01000f01,0x5555f557
 .long 0x22222222,0x88888888,0x99999999,0xaaaaaaaa
end:
