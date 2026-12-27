#!/bin/bash
# три запуска игры с разным INV_DBG (z плашки имени): 3 -> 1.0, 4 -> 3.5, 5 -> 9.0
source "$(dirname "$0")/lib.sh"
for d in 3 4 5; do
  export INV_DBG=$d
  start_x; start_game
  sleep 20; click 425 243; sleep 4
  click 210 120; sleep 1; click 200 546
  sleep 15; click 60 554; sleep 8; shot "z$d"; alive
  stop_all; sleep 3
done
