#!/bin/zsh
# Double-click to play the turn-planner bot offline on this Mac.
# Starts the local play page (planner/play_server.py) and opens it in your browser.
# Close this Terminal window (or press Ctrl-C) to stop it.
cd "$HOME/Downloads/brain/lorcana-lab" || exit 1
if lsof -nP -iTCP:8770 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "The play page is already running."
  open "http://localhost:8770/"
  exit 0
fi
( sleep 3; open "http://localhost:8770/" ) &
exec python3 -B -m planner.play_server --port 8770
