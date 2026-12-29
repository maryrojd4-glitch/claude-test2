#!/bin/bash
# «Новая игра» -> зона -> F11 (экран «Экипировка») -> снимки -> выход из экрана -> снова в зоне?
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_zone
xdotool keydown F11; sleep 0.4; xdotool keyup F11; sleep 6; shot c_after_key; alive
sleep 5; shot d_inventory; alive
key Escape; sleep 5; shot e_after_escape; alive
click 60 554; sleep 5; shot f_after_corner; alive
click 250 300; sleep 5; shot g_walk; alive
stop_all
