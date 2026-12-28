# Runs SprigCast idle with every store plugin shown, and reads what its memory holds at 5 and 16 minutes.
set -u
O=$PWD/out; mkdir -p "$O"
P=$PWD/.venv/bin/python
"$P" scratch/prep.py > "$O/prep.txt" 2>&1; tail -c 600 "$O/prep.txt"
MallocStackLogging=lite "$P" -m sprigcast.app.main > "$O/app.txt" 2>&1 & A=$!
take() { echo "== $1 $(date)"; kill -0 $A || { tail -40 "$O/app.txt"; exit 1; }
  footprint $A > "$O/foot-$1.txt" 2>&1; heap -s -H $A > "$O/heap-$1.txt" 2>&1 || heap $A > "$O/heap-$1.txt" 2>&1
  leaks --outputGraph="$O/$1.memgraph" $A > "$O/leaks-$1.txt" 2>&1; grep -i "footprint\|nodes malloced\|leaks for" "$O/leaks-$1.txt" | head; }
sleep 300; take a
for i in 1 2 3 4 5; do sleep 120; ps -o rss=,time= -p $A; done
sleep 60; take b
heap --diffFrom="$O/a.memgraph" "$O/b.memgraph" > "$O/diff.txt" 2>&1; head -70 "$O/diff.txt"
malloc_history "$O/b.memgraph" -callTree -diffFrom="$O/a.memgraph" > "$O/tree.txt" 2>&1; head -c 3000 "$O/tree.txt"
malloc_history "$O/b.memgraph" -allBySize > "$O/bysize-b.txt" 2>&1
malloc_history "$O/a.memgraph" -allBySize > "$O/bysize-a.txt" 2>&1
leaks "$O/b.memgraph" > "$O/leaked.txt" 2>&1
kill $A; rm -f "$O"/*.memgraph; gzip "$O"/bysize-*; ls -la "$O"
find ~/Library -path '*rig*ast*' -name '*.log' -exec cp {} "$O" \; 2>/dev/null; true
