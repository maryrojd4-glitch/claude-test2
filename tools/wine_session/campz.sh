#!/bin/bash
# три запуска с разным INV_DBG (z подложки сетки): 3 -> 7.9, 4 -> 9.0, 5 -> 5.0; снимок всей сетки и пустой вкладки
source "$(dirname "$0")/lib.sh"
for d in 3 4 5; do
  export INV_DBG=$d
  start_x; start_game
  sleep 20; click 425 243; sleep 4
  click 210 120; sleep 1; click 200 546
  sleep 15; click 60 554; sleep 8; shot "z${d}a"
  click 151 393; sleep 3; shot "z${d}b"; alive
  stop_all; sleep 3
done
