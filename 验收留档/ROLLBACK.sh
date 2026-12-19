#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "$#" in
  0) target=restored.js ;;
  1) target=$1 ;;
  *) echo "usage: ./ROLLBACK.sh [../web/voice.js]" >&2; exit 2 ;;
esac
original=5a34d34defc9f0c5d06adbc6f13acec7689c255c4f064326b2c526fe77360d54
modified=3dc945a9c4e7764d1ee710b46d37e404f1e23b8ade510db9d6ee675da2c70082
hash() { sha256sum -- "$1" | cut -d' ' -f1; }
if [ "$#" -eq 0 ]; then
  [ ! -L "$target" ] || exit 3
  if [ -e "$target" ]; then [ "$(hash "$target")" = "$original" ] || exit 5; fi
  cp -- voice.js "$target"
fi
[ -f "$target" ] && [ ! -L "$target" ] || exit 3
[ "$(hash before.js)" = "$original" ] || exit 4
[ "$(hash "$target")" = "$modified" ] || exit 5
cp -- before.js "$target"
[ "$(hash "$target")" = "$original" ] || exit 6
