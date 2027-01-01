#!/bin/bash
# «Новая игра» в gorge1 -> западный выход -> глобальная карта; подсказки под указателем.
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
for i in $(seq 1 6); do click 250 300; sleep 5; shot "c_walk_$i"; done; alive
click 298 374; sleep 18; shot d_map; alive
sleep 4; shot e_map2
# шаги: «c|m x y пауза» (щелчок или наведение)
n=0
while read -r a x y t; do n=$((n+1))
  if [ "$a" = c ]; then click $x $y; else xdotool mousemove $x $y; sleep 0.3; xdotool mousemove_relative 2 2; fi
  sleep $t; shot "k_$(printf %02d $n)_${a}_${x}_$y"; alive
done <<'STEPS'
m 300 175 1
m 325 185 1
m 350 180 1
m 340 200 1
m 370 190 1
m 420 240 3
c 420 240 8
c 200 560 17
c 400 470 3
c 400 470 3
c 400 470 3
c 298 374 18
m 300 175 1
m 325 185 1
m 350 180 1
m 340 200 1
m 370 190 1
c 325 185 8
c 200 560 35
STEPS
stop_all
