// A.40 sensors_poll_context_t::pollEvents. Offsets are virtual addresses.
// The 16-byte local frame stores the wake byte at +7 and canary at +8.
.text
.org 0x12708
    b init_budget
init_budget_done:
.org 0x12728
next_sensor:
.org 0x1273c
poll_again:
.org 0x1282c
    b check_read
read_ok:
.org 0x12890
    b check_poll
report_poll:
.org 0x128bc
finish:
.org 0x3867c
init_budget:
    mov w26, #8
    str w26, [sp]
    mov w26, wzr
    b init_budget_done
check_poll:
    // Keep accumulated count in w19. x0 = errno pointer. Restore the original log on failure.
    ldr w8, [x0]
    cmp w8, #4
    b.ne poll_failed
    ldr w8, [sp]
    cbz w8, poll_failed
    sub w8, w8, #1
    str w8, [sp]
    b poll_again
poll_failed:
    ldr w19, [x0]
    b report_poll
check_read:
    // w20 = remaining slots, x28 = &revents, w19 = accumulated events.
    cmp w0, w20
    b.ls valid
    strh wzr, [x28]
    cmn w0, #4
    b.eq transient
    cmn w0, #11
    b.eq transient
    cmp w0, #0
    b.lt fail
    mov w0, #-5
fail:
    mov w19, w0
    b finish
transient:
    ldr w8, [sp]
    cbz w8, fail
    sub w8, w8, #1
    str w8, [sp]
    b next_sensor
valid:
    subs w20, w20, w0
    b read_ok
