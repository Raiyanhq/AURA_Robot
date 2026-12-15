#!/bin/sh
# Build the AURA screen firmware on the Mac. Needs arduino-cli, the esp32 core and TFT_eSPI.
# Usage: scripts/build_display.sh [ili9341|st7789]     (default ili9341)
# Pins are for the ESP32-2432S028 style 240x320 board (classic ESP32, CH340 USB).
set -e
cd "$(dirname "$0")/.."
DRIVER=${1:-ili9341}
case $DRIVER in
  ili9341) CHIP="-DILI9341_2_DRIVER=1" ;;
  st7789)  CHIP="-DST7789_DRIVER=1 -DTFT_INVERSION_OFF=1" ;;
  *) echo "driver must be ili9341 or st7789" >&2; exit 1 ;;
esac
FLAGS="-DUSER_SETUP_LOADED=1 $CHIP -DTFT_WIDTH=240 -DTFT_HEIGHT=320 -DUSE_HSPI_PORT=1 \
-DTFT_MISO=12 -DTFT_MOSI=13 -DTFT_SCLK=14 -DTFT_CS=15 -DTFT_DC=2 -DTFT_RST=-1 \
-DTFT_BL=21 -DTFT_BACKLIGHT_ON=HIGH -DLOAD_GLCD=1 -DLOAD_FONT2=1 -DLOAD_FONT4=1 \
-DLOAD_FONT6=1 -DLOAD_GFXFF=1 -DSMOOTH_FONT=1 -DSPI_FREQUENCY=40000000 -DSPI_READ_FREQUENCY=16000000"
OUT=firmware/build/$DRIVER
arduino-cli compile --fqbn esp32:esp32:esp32 \
  --build-property "compiler.cpp.extra_flags=$FLAGS" --build-property "compiler.c.extra_flags=$FLAGS" \
  --output-dir "$OUT" firmware/aura_display
ls -l "$OUT"/aura_display.ino.merged.bin
