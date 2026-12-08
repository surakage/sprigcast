"""Outputs: recordings, streams (RTMP), clips (replay buffer), the virtual camera, and sign-ins to the places
you stream to.

recorder.py writes one canvas to a file; stream.py is a recorder whose "file" is a live connection;
shared.py and shared_stream.py let several outputs share one encoder; replay.py keeps the last seconds
for clips; virtualcam.py is SprigCast Camera.
"""
