#!/bin/bash
# меню -> «Новая игра»: снимки каждые несколько секунд, ролики пропускаются Escape
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; shot a_menu
click 425 200; sleep 5; shot b_after_new
click 298 443; sleep 20; shot c_after_new2
for i in 1 2 3; do click 398 474; sleep 2; done; shot c_hints
sleep 6; shot d_01; alive
stop_all
