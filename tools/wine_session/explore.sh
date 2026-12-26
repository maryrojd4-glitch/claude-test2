#!/bin/bash
# разведка: запуск, скриншот каждые 5 с, Esc каждые 15 с (пропуск заставок)
source "$(dirname "$0")/lib.sh"
start_x; start_game
for i in $(seq 1 24); do
  sleep 5; shot "t$(printf %03d $((i*5)))"; alive
  if [ $((i % 3)) -eq 0 ]; then key Escape; fi
done
xwininfo -root -tree 2>/dev/null | head -30 > "$ART/windows.txt"
stop_all
