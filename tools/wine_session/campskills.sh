#!/bin/bash
# экран «Навыки/Заклинания»: поднять навык (появляется подтверждение), вернуться; закрыть и снова открыть лагерь
source "$(dirname "$0")/lib.sh"
start_x; start_game
sleep 20; click 425 243; sleep 4
click 210 120; sleep 1; click 200 546
sleep 15; click 60 554; sleep 8; shot a_equip
click 640 475; sleep 4; shot b_skills
click 370 143; sleep 2; shot c_plus1
click 370 158; sleep 2; shot d_plus2
click 640 445; sleep 4; shot e_back
click 760 475; sleep 6; shot f_closed
click 60 554; sleep 8; shot g_reopen
alive; stop_all
