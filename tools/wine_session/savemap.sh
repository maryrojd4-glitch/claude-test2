#!/bin/bash
# загрузка сохранения -> глобальная карта с подключённой зоной
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 18; shot a_map; alive
sleep 4; shot b_map2
stop_all
