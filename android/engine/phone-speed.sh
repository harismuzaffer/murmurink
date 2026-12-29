#!/bin/bash
# Compares two ways of sharing the time in dictation on an Android phone, without installing an app: how hot does it get, and
# does it keep up? Three minutes each, starting equally warm. At most 8 minutes.
#     phone-speed.sh              the app's own pacing first, then the one of the browser with one thread, as in the first app
#     phone-speed.sh old-first    the other order; both orders together show whether the order matters
#
# Needs a cable, "USB debugging" switched on in the phone's developer options, and node. Build first: android/engine/build.py.
# Puts 52 MB into /data/local/tmp and deletes it at the end, also after Ctrl+C.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
adb="${ADB:-$(command -v adb || echo "$HOME/Android/Sdk/platform-tools/adb")}"
there=/data/local/tmp/khatt-speed
program="$here/build/arm64/khatt-speed"
LENGTH="${LENGTH:-180}"      # seconds of dictation
LONGEST_WAIT="${WAIT:-90}"   # seconds to cool down between the two

[ -f "$program" ] || { echo "First: uv run python android/engine/build.py"; exit 1; }
# -d: only a phone on a cable, never an emulator that runs beside it
"$adb" -d get-state >/dev/null || { echo "No phone found. Is it connected, and did you allow USB debugging on it?"; exit 1; }
phone() { "$adb" -d shell "$@"; }
paces="$(mktemp -d)"
trap 'phone "pkill khatt-speed; rm -rf $there"; rm -rf "$paces"' EXIT
node "$here/pacing.mjs" native > "$paces/new.json"
node "$here/pacing.mjs" browser > "$paces/old.json"
phone mkdir -p $there
"$adb" -d push "$program" "$here/build/models/ar.tzf" "$here/build/models/silero_vad.onnx" "$here/../../web/engine/samples/ar.wav" \
    "$paces/new.json" "$paces/old.json" $there/ >/dev/null
phone chmod +x $there/khatt-speed
run() { phone "cd $there && ./khatt-speed $1 ar.tzf silero_vad.onnx ar.wav $2 $3 $4"; }

# Tenths of a degree: of the phone's surface, which Android itself goes by, or of the battery where that is hidden.
warmth() {
    local skin battery
    skin=$(phone dumpsys thermalservice | sed -n '/Current temperatures from HAL/,$p' | grep -m1 "mType=3," | sed -E 's/.*mValue=([0-9]+)\.?([0-9]?).*/\1\2/') || true
    battery=$(phone dumpsys battery | sed -nE 's/^ *temperature: ([0-9]+).*/\1/p') || true
    [ ${#skin} -eq 2 ] && skin=${skin}0
    echo "${skin:-$battery}"
}
state() {
    echo "  phone at $(warmth) tenths of a degree, battery: $(phone dumpsys battery | grep -E "temperature|level|USB powered" | tr -s ' \n' ' ')"
}

echo "One reading, with one thread and with the engine's own choice of threads and cores"
state
for threads in 1 auto 1 auto; do run read $threads 3; sleep 3; done

first=new second=old
[ "$1" = old-first ] && first=old second=new
start=$(warmth)
for pacing in $first $second; do
    waited=0
    while [ "$pacing" = $second ] && [ "$(warmth)" -gt "$start" ] && [ $waited -lt "$LONGEST_WAIT" ]; do sleep 5; waited=$((waited + 5)); done
    echo; echo "Dictation, $pacing pacing, after waiting $waited s"
    [ "$(warmth)" -gt $((start + 5)) ] && echo "  NOT COMPARABLE: warmer at the start than the first one ($start)"
    state
    [ $pacing = old ] && threads=1 || threads=auto
    run live $threads "$LENGTH" $pacing.json
    run read $threads 3
    state
done
