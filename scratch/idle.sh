set -u
O=$PWD/out; mkdir -p "$O"; P=$PWD/.venv/bin/python
"$P" scratch/prep.py > "$O/prep.txt" 2>&1
MallocStackLogging=lite "$P" -m sprigcast.app.main > "$O/app.txt" 2>&1 & A=$!
sleep 240; leaks --outputGraph="$O/a.memgraph" $A > /dev/null 2>&1; sleep 180; leaks --outputGraph="$O/b.memgraph" $A > /dev/null 2>&1
heap --diffFrom="$O/a.memgraph" "$O/b.memgraph" | sed -n '/COUNT/,$p' | head -14
"$P" scratch/new_stacks.py "$O/a.memgraph" "$O/b.memgraph"
kill $A; rm -f "$O"/*.memgraph
