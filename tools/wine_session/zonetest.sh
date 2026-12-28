#!/bin/bash
# «Новая игра» -> загрузка новой зоны -> закрыть подсказку -> отдалить камеру, повернуть, пройтись
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
for i in $(seq 1 12); do xdotool click 5; sleep 0.2; done; sleep 2; shot c_zoom_out
for d in 1 2 3 4; do xdotool mousemove 799 300; sleep 1.2; xdotool mousemove 400 300; sleep 1; shot "d_pan_right_$d"; done
for d in 1 2; do xdotool mousemove 400 0; sleep 2; xdotool mousemove 400 300; sleep 1; shot "e_pan_up_$d"; done
key space; sleep 1
click 400 150; sleep 6; shot f_walk1; click 250 150; sleep 8; shot f_walk2; alive
stop_all
