"""Drawing the canvases: the render thread (engine.py) and the bridge to the native C++ engine that draws
(native_bridge.py, native_snapshot.py).

The window sends its changes to engine.py through a queue (core/events.py); engine.py hands the engine what to draw,
and the frames go to recordings and streams (output/).
"""
