| Sega CD Main-CPU Program (ip.s) - the disc's Initial Program (IP).
|
| The BIOS copies the whole IP to Work RAM at $FF0000 and jumps there. The first $584 bytes are
| Sega's security block (license screen); it then branches to $FF0584, which is where this file
| starts. All code here is position independent and runs from Work RAM, so it is safe to hand
| Word RAM over to the Sub-CPU. The BIOS stack (just below $FFFD00) is kept as-is.
    .text

    move.w #0x2700, sr

| The Sub-CPU BIOS only runs the SP's main routine after a level 2 interrupt, and that interrupt
| is raised by the Main CPU (IFL2) from its VBlank handler. Install our own handler in the BIOS
| jump table ($FFFD06 = "jmp <level 6 / VBlank>") and keep VBlank interrupts enabled.
    lea    vblank(pc), a0
    move.w #0x4EF9, 0xFFFFFD06.w
    move.l a0, 0xFFFFFD08.w

    move.b #0x00, 0x00A1200E      | Ensure Sub-CPU command byte starts at 0

    lea    0x00C00004, a4         | VDP Control
    lea    0x00C00000, a5         | VDP Data

| Initialize VDP Registers (40-cell mode, Plane A at $C000, Scroll Reset)
    move.w #0x8004, (a4)
    move.w #0x8164, (a4)          | Display ON, VBlank interrupt ON
    move.w #0x8230, (a4)          | Plane A = $C000
    move.w #0x8407, (a4)          | Plane B = $E000
    move.w #0x8700, (a4)          | Backdrop = Color 0
    move.w #0x8B00, (a4)          | Full-screen H/V scroll mode
    move.w #0x8D00, (a4)          | H-Scroll table at VRAM $0000
    move.w #0x8F02, (a4)          | Auto-increment = 2
    move.w #0x9001, (a4)          | Plane size = 64x32 cells

| Reset VSRAM (Vertical Scroll = 0 for Plane A and Plane B)
    move.l #0x40000010, (a4)
    move.l #0x00000000, (a5)

| Load Palette: Color 0 = BG, Color 1 = White Text
    move.l #0xC0000000, (a4)
    move.w #0x0800, (a5)          | Color 0: Dark Blue
    move.w #0x0EEE, (a5)          | Color 1: White

| Clear VRAM ($0000..$FFFF)
    move.l #0x40000000, (a4)
    move.w #0x7FFF, d0
clr_vram:
    move.w #0x0000, (a5)
    dbra   d0, clr_vram

| Upload 1bpp 8x8 ASCII Font (Chars 0x20..0x5F) to VRAM Tile 0..63
    bsr.w  load_font

| Draw Title
    lea    str_title(pc), a0
    moveq  #4, d0                 | X = 4
    moveq  #4, d1                 | Y = 4
    bsr.w  print_str

| Wait until the Sub-CPU program (sp.s) reports that it is up and Word RAM is ours (2M mode)
    lea    str_wait(pc), a0
    moveq  #4, d0
    moveq  #8, d1
    bsr.w  print_str

    move.w #0x2000, sr            | Enable interrupts: VBlank -> IFL2 drives the Sub-CPU
1:  cmp.b  #0x52, 0x00A1200F      | 'R' = Sub-CPU ready
    bne.s  1b

    lea    str_ready(pc), a0
    moveq  #4, d0
    moveq  #8, d1
    bsr.w  print_str

    lea    str_remote(pc), a0
    moveq  #4, d0
    moveq  #10, d1
    bsr.w  print_str

    lea    str_pc(pc), a0
    moveq  #4, d0
    moveq  #11, d1
    bsr.w  print_str

| Init Controller Ports
    move.b #0x40, 0x00A10009
    move.b #0x40, 0x00A10003
    move.b #0x40, 0x00A1000B      | Port 2: TH=Output, D0..D3 & TL=Input
    move.b #0x40, 0x00A10005      | TH = HIGH

| Wait for Start (bit 13), A (bit 12), C (bit 5), and B (bit 4) to be released
wait_release:
    bsr.w  read_pad1
    and.w  #0x3030, d0
    cmp.w  #0x3030, d0
    bne.s  wait_release

main_loop:
    bsr.w  read_pad1
    btst   #13, d0                | START (TH=0, bit 5 -> bit 13) = Dump 8KB BRAM
    beq.w  start_dump_8k
    btst   #5, d0                 | C     (TH=1, bit 5)          = Restore 8KB BRAM
    beq.w  start_restore_8k
    btst   #12, d0                | A = Dump 32KB FRAM
    beq.w  start_dump_32k
    btst   #4, d0                 | B = Restore 32KB FRAM
    beq.w  start_restore_32k
    btst   #4, 0x00A10005         | Port 2 TL low: Nano is offering a PC command
    bne.s  main_loop
    bsr.w  recv_byte
    cmp.b  #0xD1, d3              | PC asked for an 8 KB dump
    beq.w  start_dump_8k
    cmp.b  #0xC1, d3              | PC asked for an 8 KB restore
    beq.w  start_restore_8k
    cmp.b  #0xD2, d3              | PC asked for a 32 KB dump
    beq.w  start_dump_32k
    cmp.b  #0xC2, d3              | PC asked for a 32 KB restore
    beq.w  start_restore_32k
    bra.s  main_loop

| Both directions carry the same stream (scd_bram.py uses the same constants):
|   4-byte sync header, 8192 or 32768 BRAM bytes, CRC-16/CCITT of those bytes (high byte first)
    .equ   SYNC_MAGIC, 0xA5534344 | $A5 'S' 'C' 'D'

start_dump_8k:
    lea    bram_size(pc), a0
    move.w #8192, (a0)
    lea    sub_dump_cmd(pc), a0
    move.b #1, (a0)
    lea    str_total_8k(pc), a0
    bsr.w  set_total
    lea    str_done_8k(pc), a0
    bsr.w  set_done
    bra.w  start_dump

start_dump_32k:
    lea    bram_size(pc), a0
    move.w #32768, (a0)
    lea    sub_dump_cmd(pc), a0
    move.b #3, (a0)
    lea    str_total_32k(pc), a0
    bsr.w  set_total
    lea    str_done_32k(pc), a0
    bsr.w  set_done
    bra.w  start_dump

| --- DUMP BRAM TO ARDUINO NANO ---
start_dump:
    bsr.w  begin_op

    lea    str_reading(pc), a0
    moveq  #4, d0
    moveq  #12, d1
    bsr.w  print_str

    moveq  #0, d0
    move.b sub_dump_cmd(pc), d0   | Cmd 1: 8 KB, cmd 3: 32 KB. Read BRAM -> Word RAM ($201000)
    bsr.w  sub_command
    bsr.w  crc16_bram
    move.w d0, d7                 | d7 = CRC-16 of the BRAM image

    lea    str_sending(pc), a0
    moveq  #4, d0
    moveq  #12, d1
    bsr.w  print_str

| Keep TH high for ~0.35 s first. The Nano drops a half-received byte after 50 ms, so this
| guarantees it is waiting for a high nibble when the sync header starts.
    move.l #150000, d0
1:  subq.l #1, d0
    bne.s  1b

    move.b #0x4F, 0x00A1000B      | Port 2: D0..D3 + TH = Output

    move.l #SYNC_MAGIC, d5        | Sync header, most significant byte first
    moveq  #3, d6
2:  rol.l  #8, d5
    move.b d5, d3
    bsr.w  send_byte
    dbra   d6, 2b

    lea    0x00201000, a0         | BRAM buffer in Word RAM ($201000)
    moveq  #0, d6                 | Byte counter (0..8192)

dump_loop:
    move.w d6, d0
    and.w  #0x00FF, d0            | Update screen every 256 bytes
    bne.s  skip_disp_dump
    move.w d6, d0
    moveq  #15, d1                | X = 15 (right after "SENDING: 0x")
    moveq  #12, d2                | Y = 12
    bsr.w  print_hex16

skip_disp_dump:
    move.b (a0)+, d3
    bsr.w  send_byte

    addq.w #1, d6
    cmp.w  bram_size(pc), d6
    blt.s  dump_loop

    move.w bram_size(pc), d0
    moveq  #15, d1
    moveq  #12, d2
    bsr.w  print_hex16

    move.w d7, d3                 | CRC-16, high byte first
    lsr.w  #8, d3
    bsr.w  send_byte
    move.b d7, d3
    bsr.w  send_byte

    move.b #0x40, 0x00A1000B
    move.w #0x00A0, d5            | Green BG
    bsr.w  set_bg_color

    lea    str_done(pc), a0
    moveq  #4, d0
    moveq  #15, d1
    bsr.w  print_str
    bra.w  wait_release

| Send byte d3 to the Nano, high nibble first (clobbers d4)
send_byte:
    move.b d3, d4
    lsr.b  #4, d4
    bsr.s  send_nibble
    move.b d3, d4                 | Low nibble: fall through

send_nibble:
    and.b  #0x0F, d4
    move.b d4, 0x00A10005         | Data + TH LOW
1:  btst   #4, 0x00A10005         | Wait Nano TL LOW
    bne.s  1b
    or.b   #0x40, d4
    move.b d4, 0x00A10005         | TH HIGH
2:  btst   #4, 0x00A10005         | Wait Nano TL HIGH
    beq.s  2b
    rts

start_restore_8k:
    lea    bram_size(pc), a0
    move.w #8192, (a0)
    lea    sub_restore_cmd(pc), a0
    move.b #2, (a0)
    lea    sub_dump_cmd(pc), a0
    move.b #1, (a0)
    lea    str_total_8k(pc), a0
    bsr.w  set_total
    lea    str_done_8k(pc), a0
    bsr.w  set_done
    bra.w  start_restore

start_restore_32k:
    lea    bram_size(pc), a0
    move.w #32768, (a0)
    lea    sub_restore_cmd(pc), a0
    move.b #4, (a0)
    lea    sub_dump_cmd(pc), a0
    move.b #3, (a0)
    lea    str_total_32k(pc), a0
    bsr.w  set_total
    lea    str_done_32k(pc), a0
    bsr.w  set_done

| --- RESTORE BRAM FROM ARDUINO NANO ---
| BRAM is only written when the received CRC matches, and is read back afterwards to confirm.
start_restore:
    bsr.w  begin_op

    lea    str_recving(pc), a0
    moveq  #4, d0
    moveq  #12, d1
    bsr.w  print_str

    move.b #0x40, 0x00A1000B
    move.b #0x40, 0x00A10005

    moveq  #0, d7                 | Skip everything up to the sync header
1:  bsr.w  recv_byte
    lsl.l  #8, d7
    move.b d3, d7
    cmp.l  #SYNC_MAGIC, d7
    bne.s  1b

    lea    0x00201000, a0         | BRAM buffer in Word RAM ($201000)
    moveq  #0, d6

recv_loop:
    move.w d6, d0
    and.w  #0x00FF, d0
    bne.s  skip_disp_recv
    move.w d6, d0
    moveq  #15, d1
    moveq  #12, d2
    bsr.w  print_hex16

skip_disp_recv:
    bsr.w  recv_byte
    move.b d3, (a0)+

    addq.w #1, d6
    cmp.w  bram_size(pc), d6
    blt.s  recv_loop

    moveq  #0, d7
    bsr.w  recv_byte              | CRC-16 from the PC, high byte first
    move.b d3, d7
    lsl.w  #8, d7
    bsr.w  recv_byte
    move.b d3, d7

    bsr.w  crc16_bram             | Must match what we actually received
    lea    str_crcerr(pc), a0
    cmp.w  d7, d0
    bne.s  restore_failed

    lea    str_writing(pc), a0
    moveq  #4, d0
    moveq  #12, d1
    bsr.w  print_str

    moveq  #0, d0
    move.b sub_restore_cmd(pc), d0 | Cmd 2: 8 KB, cmd 4: 32 KB. Write Word RAM -> BRAM
    bsr.w  sub_command

    moveq  #0, d0
    move.b sub_dump_cmd(pc), d0   | Read BRAM back and check it took the data
    bsr.w  sub_command
    bsr.w  crc16_bram
    lea    str_verify(pc), a0
    cmp.w  d7, d0
    bne.s  restore_failed

    move.w #0x00A0, d5            | Green BG
    bsr.w  set_bg_color

    lea    str_done(pc), a0
    moveq  #4, d0
    moveq  #15, d1
    bsr.w  print_str
    bra.w  wait_release

restore_failed:                   | a0 = message
    move.w #0x000E, d5            | Red BG
    bsr.w  set_bg_color
    moveq  #4, d0
    moveq  #15, d1
    bsr.w  print_str
    bra.w  wait_release

| Receive a byte from the Nano into d3, high nibble first (clobbers d4)
recv_byte:
    bsr.s  recv_nibble
    lsl.b  #4, d4
    move.b d4, d3
    bsr.s  recv_nibble
    or.b   d4, d3
    rts

recv_nibble:
1:  btst   #4, 0x00A10005
    bne.s  1b
    move.b 0x00A10005, d4
    and.b  #0x0F, d4
    move.b #0x00, 0x00A10005
2:  btst   #4, 0x00A10005
    beq.s  2b
    move.b #0x40, 0x00A10005
    rts

| --- SUB-CPU INTERFACE ---
| VBlank: raise the Sub-CPU's level 2 interrupt (IFL2), exactly like the BIOS handler does
vblank:
    bset   #0, 0x00A12000
    rte

| Run Sub-CPU command d0 (1 = BRAM -> Word RAM, 2 = Word RAM -> BRAM) and wait until it is done.
| Word RAM belongs to the Main CPU before and after this call.
sub_command:
1:  bset   #1, 0x00A12003         | DMNA=1: hand Word RAM to the Sub-CPU...
    beq.s  1b                     | ...and repeat until the bit reads back as set
    move.b d0, 0x00A1200E         | Send command
2:  cmp.b  0x00A1200F, d0         | Sub-CPU echoes the command when finished
    bne.s  2b
    move.b #0x00, 0x00A1200E      | Acknowledge
3:  cmp.b  #0x52, 0x00A1200F      | Sub-CPU back to 'R' (ready)
    bne.s  3b
4:  btst   #0, 0x00A12003         | RET=1: Word RAM is back on the Main CPU side
    beq.s  4b
    rts

| Copy 4 characters from a0 into the total field of both progress strings.
set_total:
    lea    str_sending+20(pc), a1
    lea    str_recving+20(pc), a2
    moveq  #3, d0
1:  move.b (a0), (a1)+
    move.b (a0)+, (a2)+
    dbra   d0, 1b
    rts

set_done:
    lea    str_done(pc), a1
    moveq  #26, d0
1:  move.b (a0)+, (a1)+
    dbra   d0, 1b
    rts

| CRC-16/CCITT (poly $1021, init $FFFF) of the BRAM image at $201000 -> d0.w
| (clobbers d1-d3/a0; same result as Python's binascii.crc_hqx(data, 0xFFFF))
crc16_bram:
    lea    0x00201000, a0
    move.w bram_size(pc), d1
    subq.w #1, d1
    moveq  #-1, d0
1:  moveq  #0, d2
    move.b (a0)+, d2
    lsl.w  #8, d2
    eor.w  d2, d0
    moveq  #7, d3
2:  add.w  d0, d0                 | Shift left; carry = bit shifted out
    bcc.s  3f
    eor.w  #0x1021, d0
3:  dbra   d3, 2b
    dbra   d1, 1b
    rts

| --- VDP TEXT & HELPER ROUTINES ---
| Start of a dump/restore: amber background, clear the result line of the previous operation
begin_op:
    move.w #0x008A, d5            | Amber BG
    bsr.w  set_bg_color
    lea    str_blank(pc), a0
    moveq  #4, d0
    moveq  #15, d1
    bra.w  print_str

read_pad1:
    move.b #0x40, 0x00A10003      | TH = 1 -> reads C (bit 5), B (bit 4), R, L, D, U
    nop
    nop
    move.b 0x00A10003, d0
    move.b #0x00, 0x00A10003      | TH = 0 -> reads Start (bit 5), A (bit 4)
    nop
    nop
    move.b 0x00A10003, d1
    lsl.w  #8, d1
    and.w  #0x003F, d0
    or.w   d1, d0
    move.b #0x40, 0x00A10003      | Restore TH = 1
    rts

set_bg_color:
    move.l #0xC0000000, (a4)
    move.w d5, (a5)
    rts

print_str:
    lsl.w  #7, d1
    lsl.w  #1, d0
    add.w  d0, d1
    or.w   #0x4000, d1
    swap   d1
    move.w #0x0003, d1
    move.l d1, (a4)
1:  moveq  #0, d2
    move.b (a0)+, d2
    beq.s  2f
    sub.b  #0x20, d2
    move.w d2, (a5)
    bra.s  1b
2:  rts

print_hex16:
    movem.l d0-d4, -(sp)
    move.w d0, d3
    move.w d1, d0
    move.w d2, d1
    lsl.w  #7, d1
    lsl.w  #1, d0
    add.w  d0, d1
    or.w   #0x4000, d1
    swap   d1
    move.w #0x0003, d1
    move.l d1, (a4)
    moveq  #3, d4
1:  rol.w  #4, d3
    move.w d3, d2
    and.w  #0x000F, d2
    cmp.b  #9, d2
    ble.s  2f
    addq.b #7, d2
2:  add.b  #0x10, d2
    move.w d2, (a5)
    dbra   d4, 1b
    movem.l (sp)+, d0-d4
    rts

load_font:
    move.l #0x40000000, (a4)
    lea    font_data(pc), a0
    move.w #(64*8)-1, d0
1:  move.b (a0)+, d1
    moveq  #0, d2
    moveq  #7, d3
2:  lsl.l  #4, d2
    btst   d3, d1
    beq.s  3f
    or.b   #0x01, d2
3:  dbra   d3, 2b
    move.l d2, (a5)
    dbra   d0, 1b
    rts

    .align 2
bram_size:       .word 8192
sub_dump_cmd:    .byte 1
sub_restore_cmd: .byte 2

str_title:   .asciz "SEGA CD BRAM TOOL V1.2"
str_wait:    .asciz "WAITING FOR SUB-CPU...    "
str_ready:   .asciz "START/C = 8KB DUMP/RESTORE"
str_remote:  .asciz "A/B = 32KB DUMP/RESTORE   "
str_pc:      .asciz "OR USE THE PC APP"
str_reading: .asciz "READING BRAM...           "
str_sending: .asciz "SENDING: 0x0000 / 0x2000  "
str_recving: .asciz "RECVING: 0x0000 / 0x2000  "
str_writing: .asciz "WRITING BRAM...           "
str_done:    .asciz "DONE! 8192 BYTES OK!      "
str_done_8k: .asciz "DONE! 8192 BYTES OK!      "
str_done_32k:.asciz "DONE! 32768 BYTES OK!     "
str_total_8k: .ascii "2000"
str_total_32k:.ascii "8000"
str_crcerr:  .asciz "CRC ERROR! BRAM NOT WRITTEN"
str_verify:  .asciz "VERIFY FAILED! CHECK BRAM"
str_blank:   .asciz "                              "
    .align 2

font_data:
    .byte 0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00 | 0x20 ' '
    .byte 0x18,0x18,0x18,0x18,0x18,0x00,0x18,0x00 | 0x21 '!'
    .byte 0x6C,0x6C,0x24,0x00,0x00,0x00,0x00,0x00 | 0x22 '"'
    .byte 0x24,0x7E,0x24,0x24,0x7E,0x24,0x00,0x00 | 0x23 '#'
    .byte 0x18,0x3E,0x50,0x3C,0x12,0x7C,0x18,0x00 | 0x24 '$'
    .byte 0x62,0x64,0x08,0x10,0x26,0x46,0x00,0x00 | 0x25 '%'
    .byte 0x30,0x48,0x30,0x4A,0x44,0x3A,0x00,0x00 | 0x26 '&'
    .byte 0x18,0x18,0x10,0x00,0x00,0x00,0x00,0x00 | 0x27 '''
    .byte 0x0C,0x18,0x30,0x30,0x30,0x18,0x0C,0x00 | 0x28 '('
    .byte 0x30,0x18,0x0C,0x0C,0x0C,0x18,0x30,0x00 | 0x29 ')'
    .byte 0x00,0x24,0x18,0x7E,0x18,0x24,0x00,0x00 | 0x2A '*'
    .byte 0x00,0x18,0x18,0x7E,0x18,0x18,0x00,0x00 | 0x2B '+'
    .byte 0x00,0x00,0x00,0x00,0x18,0x18,0x30,0x00 | 0x2C ','
    .byte 0x00,0x00,0x00,0x7E,0x00,0x00,0x00,0x00 | 0x2D '-'
    .byte 0x00,0x00,0x00,0x00,0x00,0x18,0x18,0x00 | 0x2E '.'
    .byte 0x02,0x04,0x08,0x10,0x20,0x40,0x00,0x00 | 0x2F '/'
    .byte 0x3C,0x66,0x6E,0x76,0x66,0x3C,0x00,0x00 | 0x30 '0'
    .byte 0x18,0x38,0x18,0x18,0x18,0x7E,0x00,0x00 | 0x31 '1'
    .byte 0x3C,0x66,0x0C,0x18,0x30,0x7E,0x00,0x00 | 0x32 '2'
    .byte 0x3C,0x66,0x1C,0x06,0x66,0x3C,0x00,0x00 | 0x33 '3'
    .byte 0x0C,0x1C,0x3C,0x6C,0x7E,0x0C,0x00,0x00 | 0x34 '4'
    .byte 0x7E,0x60,0x7C,0x06,0x66,0x3C,0x00,0x00 | 0x35 '5'
    .byte 0x3C,0x60,0x7C,0x66,0x66,0x3C,0x00,0x00 | 0x36 '6'
    .byte 0x7E,0x06,0x0C,0x18,0x18,0x18,0x00,0x00 | 0x37 '7'
    .byte 0x3C,0x66,0x3C,0x66,0x66,0x3C,0x00,0x00 | 0x38 '8'
    .byte 0x3C,0x66,0x3E,0x06,0x66,0x3C,0x00,0x00 | 0x39 '9'
    .byte 0x00,0x18,0x18,0x00,0x18,0x18,0x00,0x00 | 0x3A ':'
    .byte 0x00,0x18,0x18,0x00,0x18,0x18,0x30,0x00 | 0x3B ';'
    .byte 0x06,0x0C,0x18,0x30,0x18,0x0C,0x06,0x00 | 0x3C '<'
    .byte 0x00,0x00,0x7E,0x00,0x7E,0x00,0x00,0x00 | 0x3D '='
    .byte 0x60,0x30,0x18,0x0C,0x18,0x30,0x60,0x00 | 0x3E '>'
    .byte 0x3C,0x66,0x0C,0x18,0x00,0x18,0x00,0x00 | 0x3F '?'
    .byte 0x3C,0x66,0x6E,0x6E,0x60,0x3E,0x00,0x00 | 0x40 '@'
    .byte 0x18,0x3C,0x66,0x7E,0x66,0x66,0x00,0x00 | 0x41 'A'
    .byte 0x7C,0x66,0x7C,0x66,0x66,0x7C,0x00,0x00 | 0x42 'B'
    .byte 0x3C,0x66,0x60,0x60,0x66,0x3C,0x00,0x00 | 0x43 'C'
    .byte 0x78,0x6C,0x66,0x66,0x6C,0x78,0x00,0x00 | 0x44 'D'
    .byte 0x7E,0x60,0x7C,0x60,0x60,0x7E,0x00,0x00 | 0x45 'E'
    .byte 0x7E,0x60,0x7C,0x60,0x60,0x60,0x00,0x00 | 0x46 'F'
    .byte 0x3C,0x66,0x60,0x6E,0x66,0x3E,0x00,0x00 | 0x47 'G'
    .byte 0x66,0x66,0x7E,0x66,0x66,0x66,0x00,0x00 | 0x48 'H'
    .byte 0x3C,0x18,0x18,0x18,0x18,0x3C,0x00,0x00 | 0x49 'I'
    .byte 0x1E,0x0C,0x0C,0x0C,0x6C,0x38,0x00,0x00 | 0x4A 'J'
    .byte 0x66,0x6C,0x78,0x6C,0x66,0x66,0x00,0x00 | 0x4B 'K'
    .byte 0x60,0x60,0x60,0x60,0x60,0x7E,0x00,0x00 | 0x4C 'L'
    .byte 0x63,0x77,0x7F,0x6B,0x63,0x63,0x00,0x00 | 0x4D 'M'
    .byte 0x66,0x76,0x7E,0x6E,0x66,0x66,0x00,0x00 | 0x4E 'N'
    .byte 0x3C,0x66,0x66,0x66,0x66,0x3C,0x00,0x00 | 0x4F 'O'
    .byte 0x7C,0x66,0x7C,0x60,0x60,0x60,0x00,0x00 | 0x50 'P'
    .byte 0x3C,0x66,0x66,0x6E,0x3C,0x0E,0x00,0x00 | 0x51 'Q'
    .byte 0x7C,0x66,0x7C,0x6C,0x66,0x66,0x00,0x00 | 0x52 'R'
    .byte 0x3C,0x60,0x3C,0x06,0x66,0x3C,0x00,0x00 | 0x53 'S'
    .byte 0x7E,0x18,0x18,0x18,0x18,0x18,0x00,0x00 | 0x54 'T'
    .byte 0x66,0x66,0x66,0x66,0x66,0x3C,0x00,0x00 | 0x55 'U'
    .byte 0x66,0x66,0x66,0x66,0x3C,0x18,0x00,0x00 | 0x56 'V'
    .byte 0x63,0x63,0x6B,0x7F,0x77,0x63,0x00,0x00 | 0x57 'W'
    .byte 0x66,0x3C,0x18,0x3C,0x66,0x66,0x00,0x00 | 0x58 'X'
    .byte 0x66,0x66,0x3C,0x18,0x18,0x18,0x00,0x00 | 0x59 'Y'
    .byte 0x7E,0x0C,0x18,0x30,0x60,0x7E,0x00,0x00 | 0x5A 'Z'
    .byte 0x3C,0x30,0x30,0x30,0x30,0x3C,0x00,0x00 | 0x5B '['
    .byte 0x40,0x20,0x10,0x08,0x04,0x02,0x00,0x00 | 0x5C '\'
    .byte 0x3C,0x0C,0x0C,0x0C,0x0C,0x3C,0x00,0x00 | 0x5D ']'
    .byte 0x10,0x38,0x6C,0x00,0x00,0x00,0x00,0x00 | 0x5E '^'
    .byte 0x00,0x00,0x00,0x00,0x00,0x00,0x7E,0x00 | 0x5F '_'

    