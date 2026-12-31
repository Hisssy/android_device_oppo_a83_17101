SECTIONS {
    . = 0x5b40;
    .text : { entry.o(.text) unpack.o(.text) *(.rodata*) }
    original_rest = 0x3034;
}
