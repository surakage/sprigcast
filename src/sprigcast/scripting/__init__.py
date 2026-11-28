"""Small scripts that tend a stream: switch blooms on a timer, count down into a text, react to an event.

They run in a helper process of their own (runner.py), never inside SprigCast: a script that raises, loops
forever or crashes can't hold the picture or a stream, and its Python can't slow SprigCast's. They reach SprigCast
through the same actions and events the SprigCast API gives connected apps (host.py).
"""
