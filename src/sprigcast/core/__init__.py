"""Engine-side data model. Nothing in this package imports Qt.

scene.py is the heart: canvases, blooms and sprigs (Scene), leaves (SourceConfig + SceneItem), filters,
outputs and the whole garden (SceneCollection), saved as JSON. gardens.py switches gardens and paths,
filters.py holds the filters, events.py the messages between the window and the engine, lang.py the tr()
that translates text.
"""
