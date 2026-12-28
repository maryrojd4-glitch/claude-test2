#!/bin/bash
# «Новая игра» -> новая зона -> закрыть подсказку -> снимки; отдалить камеру; идти влево-вверх щелчками
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
for i in 1 2 3; do xdotool click 5; sleep 0.3; done; sleep 2; shot c_zoom
for i in $(seq 1 8); do click 250 170; sleep 5; shot "d_walk_$i"; done; alive
sleep 4; shot e_dialog
click 298 374; sleep 15; shot f_after_exit_1; alive      # «Покинуть игровую зону?» -> да (если окно открыто)
sleep 15; shot f_after_exit_2; alive
stop_all
