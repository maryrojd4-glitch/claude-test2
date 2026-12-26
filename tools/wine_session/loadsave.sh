#!/bin/bash
# меню -> Старая игра -> выбрать сохранение -> загрузить; скриншоты до 60 с после загрузки
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4; shot a_list
click 210 120; sleep 1; shot b_selected
click 200 546; sleep 3; shot c_load1
for i in $(seq 1 14); do sleep 5; shot "d_$(printf %02d $i)"; alive; done
stop_all
