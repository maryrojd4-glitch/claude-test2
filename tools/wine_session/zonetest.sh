#!/bin/bash
# «Новая игра» -> лёгкий/тяжёлый -> ролики пропускаются -> снимки загруженной зоны
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; shot a_menu
click 425 200; sleep 4; shot b_difficulty
click 298 443; sleep 8; shot c_start; alive
for i in $(seq 1 4); do key Escape; sleep 3; shot "d_$i"; alive; done
for i in $(seq 1 6); do sleep 8; shot "e_$i"; alive; done
stop_all
