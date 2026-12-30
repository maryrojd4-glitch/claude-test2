#!/bin/bash
# «Новая игра» (Развалины, рядом с выходом) -> идти вверх в выход -> «да» -> глобальная карта
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
for i in 1 2 3 4; do click 398 474; sleep 2; done; key Escape; sleep 2; shot b_clean
click 400 170; sleep 7; shot c_walk1; click 400 170; sleep 7; shot d_walk2
click 298 374; sleep 16; shot e_map; alive
sleep 6; shot f_map2
for p in "250 250" "400 250" "550 250" "250 400" "400 400" "550 400"; do
  xdotool mousemove $p; sleep 1.5; shot "g_hover_${p/ /_}"
done
alive
stop_all
