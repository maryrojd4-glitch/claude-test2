#!/bin/bash
# меню -> «Старая игра» (пункт загрузки): скриншоты экрана загрузки
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; shot a_menu
click 425 243; sleep 4; shot b_after_old
click 425 243; sleep 4; shot c_after_old2
mouse=$(xdotool getmouselocation); echo "$mouse"
sleep 5; shot d_later; alive
stop_all
