#!/bin/bash
# загрузка -> лагерь -> набор скриншотов экрана «Экипировка»
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 15; click 60 554; sleep 8; shot camp; alive
stop_all
