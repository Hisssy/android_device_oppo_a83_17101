.text
.global entry
entry:
    mov w9, #4224
    cmp w2, w9
    b.ne fallback
    cmp w3, #3136
    b.ne fallback
    mov w9, #5280
    cmp w4, w9
    b.ne fallback
    mov w9, #8448
    cmp w5, w9
    b.ne fallback
    cmp w6, #10
    b.ne fallback
    b neon_unpack
fallback:
    orr w14, wzr, #1
    b original_rest
