#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'Usage: %s STOCK_DTB NEW_OUTPUT_DTB\n' "${0##*/}" >&2
    exit 2
fi

stock=$1
output=$2
emi=/emi@10219000
usb=/usb0@11200000
sys_timer=/sys_timer@10017000
keypad=/kp@10010000
volume_keys=/volume-keys
optical=/i2c@11014000/alsps-apds9921@53
optical_irq=/als
motion=/i2c@11014000/accel-lis3dh@19
motion_irq=/gse_1
flash=/flashlights_lm3642
flash_i2c=/i2c@11017000/strobe_main@63
switch_low=/pinctrl@10005000/charger_gpio_as_output_low
stock_emi='0 10219000 0 1000 0 1022d000 0 1000 0 10235000 0 1000 0 10226000 0 1000'

if [[ -e $output || -L $output ]]; then
    printf 'Destination already exists: %s\n' "$output" >&2
    exit 1
fi
if [[ $(fdtget -t s "$stock" / compatible) != mediatek,mt6763 ||
      $(fdtget -t x "$stock" "$emi" reg) != "$stock_emi" ||
      $(fdtget -t s "$stock" "$usb" compatible) != mediatek,mt6763-usb20 ||
      $(fdtget -t s "$stock" "$sys_timer" compatible) != mediatek,sys_timer ||
      $(fdtget -t x "$stock" "$sys_timer" reg) != '0 10017000 0 1000' ||
      $(fdtget -t u "$stock" "$keypad" keypad,volume-up) != '11 92 0' ||
      $(fdtget -t u "$stock" "$keypad" keypad,volume-down) != '11 94 0' ||
      $(fdtget -t x "$stock" "$switch_low/pins_cmd_dat" pins) != 300 ||
      $(fdtget -t s "$stock" "$optical" compatible) != mediatek,apds9921 ||
      $(fdtget -t x "$stock" "$optical_irq" interrupts) != '6 2' ||
      $(fdtget -t s "$stock" "$motion" compatible) != oppo,lis3dh ||
      $(fdtget -t x "$stock" "$motion_irq" interrupts) != '4 2' ||
      $(fdtget -t s "$stock" "$flash_i2c" compatible) != mediatek,strobe_main ||
      $(fdtget -t x "$stock" "$flash_i2c" reg) != 63 ]] ||
   ! fdtget "$stock" "$switch_low/pins_cmd_dat" output-low >/dev/null; then
    printf 'Unexpected stock A83 DTB layout: %s\n' "$stock" >&2
    exit 1
fi
switch_phandle=$(fdtget -t x "$stock" "$switch_low" phandle)
volume_up_pins=$(fdtget -t u "$stock" "$keypad" pinctrl-0)
volume_down_pins=$(fdtget -t u "$stock" "$keypad" pinctrl-1)

stage=$(mktemp -- "$(dirname -- "$output")/.a83-dtb-XXXXXX")
trap 'rm -f -- "$stage"' EXIT
cp -- "$stock" "$stage"
fdtput -t s "$stage" / compatible oppo,a83 mediatek,mt6763
fdtput -t s "$stage" "$usb" pinctrl-names default
fdtput -t x "$stage" "$usb" pinctrl-0 "$switch_phandle"
fdtput -t s "$stage" "$sys_timer" reg-names sys_timer_base
# The Base driver indexes EMI resources as CEN, MPU, CHA, CHB.
fdtput -t x "$stage" "$emi" reg \
    0 10219000 0 1000 0 10226000 0 1000 0 1022d000 0 1000 0 10235000 0 1000

# A.40 uses dedicated active-low GPIO interrupts for both volume keys.
fdtput -c "$stage" "$volume_keys" "$volume_keys/volume-up" "$volume_keys/volume-down"
fdtput -t s "$stage" "$volume_keys" compatible gpio-keys
fdtput -t s "$stage" "$volume_keys" pinctrl-names default
fdtput -t u "$stage" "$volume_keys" pinctrl-0 "$volume_up_pins" "$volume_down_pins"
fdtput -t u "$stage" "$volume_keys/volume-up" linux,code 115
fdtput -t u "$stage" "$volume_keys/volume-up" gpios 11 92 1
fdtput -t u "$stage" "$volume_keys/volume-down" linux,code 114
fdtput -t u "$stage" "$volume_keys/volume-down" gpios 11 94 1
# Describe the APDS9921 GPIO IRQ and pin configuration on its I2C client.
fdtput -t s "$stage" "$optical" compatible oppo,a83-apds9921 mediatek,apds9921
fdtput -t x "$stage" "$optical" interrupt-parent "$(fdtget -t x "$stock" "$optical_irq" interrupt-parent)"
fdtput -t x "$stage" "$optical" interrupts 6 2
# A.40 APDS part 0xb3 calibration parameters returned by the stock ioctl.
fdtput -t u "$stage" "$optical" oppo,ps-adjust-params \
    30 60 80 20 30 800 850 0 850 8000 60 5 900 140 180
fdtput -t s "$stage" "$optical" pinctrl-names default
fdtput -t x "$stage" "$optical" pinctrl-0 "$(fdtget -t x "$stock" "$optical_irq" pinctrl-1)"

# Bind the A.40 rear strobe and hold its HWEN high in chip standby.
fdtput -t s "$stage" "$flash_i2c" compatible mediatek,flashlights_lm3642_i2c mediatek,strobe_main
fdtput -t x "$stage" "$flash" pinctrl-0 "$(fdtget -t x "$stock" "$flash" pinctrl-1)"
fdtput -c "$stage" "$flash/rear"
fdtput -t u "$stage" "$flash/rear" type 0
fdtput -t u "$stage" "$flash/rear" ct 0
fdtput -t u "$stage" "$flash/rear" part 0

# Connect the LIS3DH motion interrupt to the existing A.40 EINT line.
fdtput -t x "$stage" "$motion" interrupt-parent "$(fdtget -t x "$stock" "$motion_irq" interrupt-parent)"
fdtput -t x "$stage" "$motion" interrupts 4 2

mv -T -n -- "$stage" "$output"
if [[ -e $stage ]]; then
    printf 'Destination already exists: %s\n' "$output" >&2
    exit 1
fi
sha256sum -- "$output"
