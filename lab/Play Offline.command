#!/bin/zsh
# Double-click to open the local table; no network or training process is used.
cd -- "${0:A:h}" || exit 1
python3 -B -m planner.offline_play
if [[ $? -ne 0 ]]; then
  read -r "reply?Press Return to close. "
fi
