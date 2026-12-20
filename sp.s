| Sega CD Sub-CPU Program (sp.s) - BRAM <-> Word RAM copier driven by the Main CPU (ip.s)
|
| The Sub-CPU BIOS loads this module to $6000 and uses the jump table below:
|   sp_init : called once, with level 2 interrupts masked - must return quickly
|   sp_main : called after the first level 2 interrupt (raised by the Main CPU's VBlank handler)
|   sp_irq  : called with JSR from the BIOS level 2 handler on every interrupt - must end in RTS
|
| Handshake through the communication flags ($FF800E = Main -> Sub, $FF800F = Sub -> Main):
|   Sub writes 'R' ($52) when idle. Main hands over Word RAM and writes a command (1 or 2).
|   Sub does the work, returns Word RAM, echoes the command. Main writes 0. Sub writes 'R' again.
    .text

| Exact 32-byte Sega CD SP Header (sp_jump sits at exact byte offset 0x20)
    .ascii "MAIN       "        | 0x00: Module name (11 bytes)
    .byte  0x00                   | 0x0B: Flag (1 byte)
    .word  0x0001                 | 0x0C: Version (2 bytes)
    .word  0x0000                 | 0x0E: Type (2 bytes)
    .long  0x00000000             | 0x10: Next module (4 bytes)
    .long  0x00000800             | 0x14: Module size
    .long  0x00000020             | 0x18: Offset to jump table (exact 0x20)
    .long  0x00000000             | 0x1C: Work RAM size (4 bytes)

sp_jump:                          | Starts at exact offset 0x20
    .word  sp_init - sp_jump
    .word  sp_main - sp_jump
    .word  sp_irq  - sp_jump
    .word  0x0000

sp_init:
    move.b #0x00, 0xFFFF800F.w    | Not ready yet
    rts

sp_irq:
    rts

sp_main:
    lea    0xFFFF8003.w, a2       | Memory mode register (bit 0 = RET, bit 1 = DMNA, bit 2 = MODE)

| The BIOS leaves Word RAM in 1M mode after its boot screens: switch to 2M mode...
1:  btst   #2, (a2)
    beq.s  2f
    bclr   #2, (a2)
    bra.s  1b
2:  bsr.w  wram_release           | ...and make sure the Main CPU owns it while we are idle

ready:
    move.b #0x52, 0xFFFF800F.w    | 'R' = ready for a command

poll_loop:
    move.b 0xFFFF800E.w, d0
    cmp.b  #0x01, d0
    beq.s  do_dump
    cmp.b  #0x02, d0
    beq.s  do_restore
    cmp.b  #0x03, d0
    beq.s  do_dump_32k
    cmp.b  #0x04, d0
    beq.s  do_restore_32k
    bra.s  poll_loop

do_dump:
    move.w #8192-1, d1
    bra.s  dump_copy
do_dump_32k:
    move.w #32768-1, d1
dump_copy:
    bsr.w  wram_acquire
    lea    0x00FE0001, a0         | Internal BRAM (odd bytes)
    lea    0x00081000, a1         | Word RAM + 0x1000 (Main CPU $201000)
1:  move.b (a0), (a1)+
    addq.l #2, a0
    dbra   d1, 1b
    bra.s  cmd_done

do_restore:
    move.w #8192-1, d1
    bra.s  restore_copy
do_restore_32k:
    move.w #32768-1, d1
restore_copy:
    bsr.w  wram_acquire
    lea    0x00081000, a0         | Word RAM + 0x1000 (Main CPU $201000)
    lea    0x00FE0001, a1         | Internal BRAM (odd bytes)
1:  move.b (a0)+, (a1)
    addq.l #2, a1
    dbra   d1, 1b

cmd_done:
    bsr.w  wram_release
    move.b d0, 0xFFFF800F.w       | Echo the command = done
1:  tst.b  0xFFFF800E.w           | Wait for the Main CPU to acknowledge
    bne.s  1b
    bra.s  ready

| Take 2M Word RAM after the Main CPU has handed it over (same sequence the BIOS uses)
wram_acquire:
    btst   #0, (a2)               | RET=0: already on our side
    beq.s  3f
1:  btst   #1, (a2)               | Wait for the Main CPU to set DMNA
    beq.s  1b
2:  bclr   #0, (a2)
    btst   #0, (a2)
    bne.s  2b
3:  rts

| Give 2M Word RAM back to the Main CPU (RET=1)
wram_release:
1:  bset   #0, (a2)
    btst   #0, (a2)
    beq.s  1b
    rts
