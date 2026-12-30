#!/usr/bin/env bash
# Host-only R02 checks. Does not write to the R02 release or communicate with a device.
set -euo pipefail
cd "$(dirname "$0")"
old=../../revisions/R02
tmp=$(mktemp -d)
pid=""
cleanup() {
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
g++ -std=c++17 -I"$old/firmware/include" "$old/firmware/tests/test_core.cpp" -o "$tmp/core"
g++ -std=c++17 -I"$old/firmware/include" "$old/firmware/tests/simulator.cpp" -pthread -o "$tmp/simulator"
g++ -std=c++17 -I"$old/firmware/include" telemetry.cpp -o "$tmp/telemetry"
"$tmp/core"
"$tmp/telemetry"
java -m jdk.compiler/com.sun.tools.javac.Main -source 17 -target 17 -Xlint:-options -encoding UTF-8 -d "$tmp" "$old"/software/desktop/src/main/java/ru/spimshaski/lezhandr/*.java
java -Djava.awt.headless=true -cp "$tmp" ru.spimshaski.lezhandr.DesktopApp --self-test
"$tmp/simulator" 18765 &
pid=$!
sleep .6
kill -0 "$pid"
java -cp "$tmp" ru.spimshaski.lezhandr.IntegrationTest 18765
