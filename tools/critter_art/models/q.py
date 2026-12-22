"""Renders everything named in queue.txt that isn't done, two at a time, until stop.txt appears."""
import os, subprocess, time
from concurrent.futures import ThreadPoolExecutor
taken=set()
def work(_):
    while not os.path.exists("stop.txt"):
        names=[n for n in open("queue.txt").read().split() if n not in taken]
        if not names: time.sleep(3); continue
        n=names[0]; taken.add(n); out,_,name=n.rpartition("/"); out=out or "cel"
        r=subprocess.run(["../v/bin/python","render.py",name,out],capture_output=True,text=True)
        print(n,[l for l in (r.stdout+r.stderr).splitlines() if "S/frame" in l or "Error" in l][-1:],flush=True)
with ThreadPoolExecutor(4) as p: list(p.map(work,range(4)))
