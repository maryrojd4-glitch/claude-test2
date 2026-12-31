#!/bin/bash
# «Новая игра» в gorge1 -> западный выход -> глобальная карта; подсказки под указателем.
# Если задан tools/wine_session/roundtrip.clicks («x y пауза» по строке), щёлкает по этим точкам.
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
for i in $(seq 1 6); do click 250 300; sleep 5; shot "c_walk_$i"; done; alive
click 298 374; sleep 18; shot d_map; alive
sleep 4; shot e_map2
f="$(dirname "$0")/roundtrip.clicks"
if [ -s "$f" ]; then
  n=0
  while read -r a x y t; do n=$((n+1))
    if [ "$a" = c ]; then click $x $y; else xdotool mousemove $x $y; sleep 0.3; xdotool mousemove_relative 2 2; fi
    sleep $t; shot "k_$(printf %02d $n)_${a}_${x}_$y"; alive; done < "$f"
else
  for y in 150 200 250 300 350; do for x in 200 280 360 440 520; do
    xdotool mousemove $x $y; sleep 0.3; xdotool mousemove_relative 2 2; sleep 0.8; shot "h_${x}_$y"; done; done
fi
stop_all
