#!/bin/bash
# «Новая игра» -> новая зона -> отдалить камеру; осмотр: поворот камеры и несколько шагов
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
for i in 1 2 3 4 5 6; do xdotool click 5; sleep 0.3; done; sleep 2; shot c_zoom
click 400 420; sleep 6; shot d_south; click 620 300; sleep 6; shot e_east; click 400 180; sleep 7; shot f_north
click 180 300; sleep 7; shot g_west; alive
stop_all
