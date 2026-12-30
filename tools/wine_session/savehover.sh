#!/bin/bash
# загрузка сохранения -> глобальная карта: подсказки под указателем, поворот острова
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 18; shot a_map; alive
hover() { for y in 170 220 270 320; do for x in 150 230 310 370 440; do
  xdotool mousemove $x $y; sleep 0.3; xdotool mousemove_relative 2 2; sleep 0.8; shot "$1_${x}_$y"; done; done; }
hover h
xdotool mousemove 762 560; xdotool mousedown 1; sleep 1.5; xdotool mouseup 1; sleep 2; shot i_turned; hover j
alive; stop_all
