#!/bin/bash
# лагерь -> клики по значкам вкладок под сеткой (проверка зон нажатия и рамок пустых ячеек)
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 15; click 60 554; sleep 8; shot t0_all
for i in 0 1 2 3 4 5; do click $((23+32*i)) 460; sleep 2; shot "t$((i+1))_tab$i"; done
alive; stop_all
