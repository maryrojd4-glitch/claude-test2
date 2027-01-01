#!/bin/bash
# «Новая игра» в river1 -> западный выход -> глобальная карта -> участок ущелья -> прибытие
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
click 180 300; sleep 8; shot c_walk; click 298 374; sleep 6; click 300 376; sleep 20; shot d_map; alive
n=0
while read -r a x y t; do n=$((n+1))
  if [ "$a" = c ]; then click $x $y; else xdotool mousemove $x $y; sleep 0.3; xdotool mousemove_relative 2 2; fi
  sleep $t; shot "k_$(printf %02d $n)_${a}_${x}_$y"; alive
done <<'STEPS'
m 325 185 1
m 370 190 1
m 300 175 1
c 300 376 12
m 325 185 2
c 325 185 8
c 200 560 30
c 400 470 3
c 400 470 3
c 480 190 8
c 500 150 8
c 520 130 8
c 560 130 8
c 540 200 8
c 300 376 20
m 350 185 2
m 380 182 2
m 410 180 2
m 440 185 2
c 380 182 8
c 200 560 30
c 400 470 3
STEPS
stop_all
