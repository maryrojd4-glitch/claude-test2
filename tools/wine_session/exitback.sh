#!/bin/bash
# «Новая игра» в river1 -> западный выход -> глобальная карта -> участок ущелья -> прибытие
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 200; sleep 4; click 298 443; sleep 14; shot a_loaded; alive
key Escape; sleep 2; shot b_clean
click 180 300; sleep 8; shot c_walk; click 298 374; sleep 6; click 300 376; sleep 20; shot d_map; alive
# идти к восточному выходу разными шагами, пока игра не спросит про выход (экран становится серым)
sat() { import -window root png:- 2>/dev/null | convert png:- -colorspace HSL -channel G -separate -format '%[fx:int(1000*mean)]' info:; }
to_exit() {
  local i=0 p v
  for p in "450 260" "455 255" "465 250" "470 240" "450 250" "480 240" "460 230" "490 250" "470 220" "500 230" "480 200" "520 210" "450 270" "500 190"; do
    i=$((i+1)); click $p; sleep 6; shot "x_$(printf %02d $i)"; v=$(sat); echo "sat $v"
    if [ "$v" -lt 60 ]; then break; fi
  done
  click 298 374; sleep 6; click 300 376; sleep 20; shot x_map; alive
}
n=0
while read -r a x y t; do n=$((n+1))
  if [ "$a" = e ]; then to_exit; continue; fi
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
e 0 0 1
m 350 185 2
m 380 182 2
m 410 180 2
m 440 185 2
c 380 182 8
c 200 560 30
c 400 470 3
STEPS
stop_all
