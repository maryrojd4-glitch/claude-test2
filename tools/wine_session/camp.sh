#!/bin/bash
# загрузка сохранения -> кнопка лагеря на глобальной карте -> скриншоты
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 15; shot a_map
click 60 554; sleep 5; shot b_camp1
sleep 5; shot c_camp2; alive
stop_all
