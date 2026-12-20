"""Makes (or updates) the PUBLIC YouTube stream the place's key goes to, starting by itself when SprigCast sends. Dry run unless --apply."""
import sys,json; from pathlib import Path
from PySide6.QtCore import QCoreApplication
a=QCoreApplication([]); a.setOrganizationName("Slothbloom"); a.setApplicationName("SprigCast")
from sprigcast.output import stream_details as sd, keys
TITLE="🌸 Play Word Bloom in chat! Duels, chat games & music 24/7 | SprigCast, the free streaming app"
TEXT="""SprigCast is a free, open-source streaming app for Windows, Mac and Linux. Everything on screen is made with it, and this stream goes to Twitch and YouTube at the same time. Get it at https://sprigcast.slothbloom.com

How to play: when the Word Bloom flower is up, type any word you can make from its letters. Twitch and YouTube chat share one board, so the first right answer wins. Chatting also brings your walker onto the hill: try !jump, !wave or !dance, challenge someone with !duel @name 50, and type !commands for more.

Join us on Discord:
SprigCast: https://discord.gg/fgMD33XrhM
SlothBloom: https://discord.gg/56RQ4XqmYh

🎵 Music: original tracks owned by SlothBloom. © 2026 SlothBloom, all rights reserved."""
assert len(TITLE)<=100,len(TITLE)
out=[o for o in json.loads((Path.home()/"Library/Preferences/Slothbloom/SprigCast/paths/path-slothbloom-24-7.json").read_text())["outputs"] if o["service"]=="youtube" or "youtube.com" in (o.get("server") or "")][0]
ref=next((v for k,v in out.items() if "key" in k and isinstance(v,str)),None); key=keys.get_key(ref); now=sd._youtube_load(key)
print("title",len(TITLE),"characters | key saved:",bool(key),"| waiting stream already:",bool(now.broadcast_id))
_call=sd._yt
def _low(token,method,path,body=None):
    """SprigCast doesn't set a new stream's latency (YouTube then uses normal). The owner wants low (2026-12-20)."""
    if method=="POST" and path.startswith("liveBroadcasts?"): body={**body,"contentDetails":{**body.get("contentDetails",{}),"latencyPreference":"low"}}
    return _call(token,method,path,body)
sd._yt=_low
if "--apply" in sys.argv:
    d=sd.Details(title=TITLE,description=TEXT,privacy="public",broadcast_id=now.broadcast_id,starts=now.starts,video_category="20",tags=["SprigCast","Word Bloom","chat games","word game","multistream","24/7","streaming app"])
    sd._youtube_save(d,None,key); print("https://www.youtube.com/watch?v="+d.broadcast_id,d.note)
    for i in sd._with_token("youtube",lambda k: _call(k,"GET","liveBroadcasts?part=contentDetails,status&id="+d.broadcast_id)).get("items",[]): print("latency:",i["contentDetails"].get("latencyPreference"),"|",i["status"]["privacyStatus"])
