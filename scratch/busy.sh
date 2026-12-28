set -u
O=$PWD/out; mkdir -p "$O"; P=$PWD/.venv/bin/python
sed -i '' 's/(1280, 720) if c.width >= c.height else (720, 1280); c.fps = 30/(320, 180) if c.width >= c.height else (180, 320); c.fps = 30/' .github/sanity/soak.py
MallocStackLogging=lite "$P" .github/sanity/soak.py --python "$P" --out "$O/soak" --minutes 21 --cycle 25,55,40 > "$O/soak.txt" 2>&1 & S=$!
cyc() { grep -c "rest" "$O/soak.txt"; }
app() { pgrep -f "sprigcast.app.main" | head -1; }
sleep 420; A=$(app); echo "app $A"; tail -5 "$O/soak.txt"; leaks --outputGraph="$O/a.memgraph" $A > /dev/null 2>&1
sleep 720; tail -8 "$O/soak.txt"; leaks --outputGraph="$O/b.memgraph" $A > /dev/null 2>&1
heap --diffFrom="$O/a.memgraph" "$O/b.memgraph" | sed -n '/COUNT/,$p' | head -45
for c in Swift.StringStorage '@autoreleasepool content'; do echo "=== $c"; malloc_history "$O/b.memgraph" -callTree -invert -ignoreThreads "$c" 2>&1 | cut -c1-170 | head -70; done
echo "=== big"; heap -s "$O/b.memgraph" | sed -n '/COUNT/,$p' | head -30
wait $S; tail -30 "$O/soak.txt"; rm -f "$O"/*.memgraph
