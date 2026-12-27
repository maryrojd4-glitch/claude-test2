# общие функции сессии: Xvfb 800x600, запуск игры, скриншоты, xdotool
export WINEDLLOVERRIDES="ddraw=n,b"
export DISPLAY=:99
start_x() { Xvfb :99 -screen 0 800x600x24 >"$ART/xvfb.log" 2>&1 & XPID=$!; sleep 2; }
start_game() {
  cd "$(dirname "$GAME_EXE")"
  wine "$(basename "$GAME_EXE")" >"$ART/game-stdout.log" 2>"$ART/game-stderr.log" &
  GPID=$!
}
shot() { import -window root "$ART/shots/$1.png" 2>>"$ART/shots.err"; echo "shot $1"; }
alive() { if pgrep -f 'game.exe' >/dev/null; then echo "game alive"; else echo "GAME NOT RUNNING"; fi; }
click() { xdotool mousemove "$1" "$2"; sleep 0.3; xdotool mousemove_relative 1 1; sleep 0.2; xdotool mousedown 1; sleep 0.15; xdotool mouseup 1; sleep 0.5; }
key() { xdotool key "$1"; sleep 0.5; }
stop_all() { pkill -f game.exe; sleep 2; wineserver -k 2>/dev/null; kill $XPID 2>/dev/null; }
