"""Drawing the canvases: the render thread (engine.py), the Python compositor (compositor.py) and the bridge
to the native C++ engine (native_bridge.py, native_snapshot.py).

The window sends its changes to engine.py through a queue (core/events.py); engine.py draws, or hands the
drawing to the native engine, and feeds the frames to recordings and streams (output/).
"""
