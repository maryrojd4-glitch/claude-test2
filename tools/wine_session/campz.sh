#!/bin/bash
# подложка сетки: полная вкладка и пустая вкладка
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 15; click 60 554; sleep 8; shot full
click 151 393; sleep 3; shot empty
click 87 393; sleep 3; shot few
alive; stop_all
