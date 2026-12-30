#!/bin/bash
# Кнопка из зоны -> снять рубаху -> выйти -> зона -> снова открыть (изменение сохранилось?) -> надеть обратно -> выйти
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 3; shot b_zone
click 750 198; sleep 7; shot c_inventory; alive
click 548 150; sleep 4; shot d_click_shirt; alive
click 760 475; sleep 6; shot e_zone_after; alive
click 750 198; sleep 7; shot f_reopen; alive
click 110 560; sleep 4; shot g_click_strip; alive
key Escape; sleep 6; shot h_zone_end; alive
click 250 250; sleep 5; shot i_walk; alive
stop_all
