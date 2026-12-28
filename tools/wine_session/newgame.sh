#!/bin/bash
# меню -> «Новая игра»: снимки каждые несколько секунд, ролики пропускаются Escape
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; shot a_menu
click 425 200; sleep 5; shot b_after_new
click 425 200; sleep 5; shot c_after_new2
for i in $(seq 1 10); do key Escape; sleep 6; shot "d_$(printf %02d $i)"; alive; done
stop_all
