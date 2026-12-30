#!/bin/bash
# «Новая игра» -> зона -> щелчок по кнопке лагеря -> экран -> кнопка выхода экрана -> зона -> снова кнопка -> Esc -> ходьба
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 3; shot b_zone_button
click 750 198; sleep 7; shot c_inventory; alive
click 760 475; sleep 6; shot d_after_exit_button; alive
click 750 198; sleep 7; shot e_inventory_again; alive
key Escape; sleep 6; shot f_after_escape; alive
click 250 250; sleep 5; shot g_walk; alive
xdotool keydown F11; sleep 0.4; xdotool keyup F11; sleep 6; shot h_key; alive
key Escape; sleep 5; shot i_end; alive
stop_all
