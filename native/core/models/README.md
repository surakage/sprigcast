# The engine's models

## `selfie-wide.scseg`: the Background filter's person finder

Built into `sprigcore.dll` (CMakeLists.txt turns it into `segmenter_model.h`) and run by `src/segmenter.cpp` as
compute shaders. 256 x 144 RGB in (0 to 1), one channel out (1 = a person).

Made from MediaPipe Selfie Segmentation, landscape (`selfie_segmenter_landscape.tflite`, float16) by Google,
licensed under the [Apache License, Version 2.0](https://www.apache.org/licenses/LICENSE-2.0)
([model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20MediaPipe%20Selfie%20Segmentation.pdf)).
Changes made here: converted to ONNX (tf2onnx, as the old Background remover did; its
`models/background/selfie-wide-v1.onnx` is in git history at 940808d), then to SprigCast's own layer list with
`tools/make_segmenter.py`, which folds each activation into the layer before it and keeps the weights as float16.
The weights are unchanged.

Remaking it:

    git show 940808d:models/background/selfie-wide-v1.onnx > selfie-wide-v1.onnx
    pip install onnx onnxruntime numpy
    python native/core/tools/make_segmenter.py selfie-wide-v1.onnx native/core/models/selfie-wide.scseg --check

`--check` runs the program in numpy and compares it with ONNX Runtime (largest difference 0.00000 on
2026-11-21).

## `face-detect.scface` and `face-mesh.scface`: the face finder

Built into the engine (CMakeLists.txt turns them into `face_models.h`) and run on the CPU by `src/face_finder.cpp`
on its own worker thread, only while a plugin wants faces. No AI library ships.

- `face-detect.scface`: MediaPipe BlazeFace, short range (`blaze_face_short_range.tflite`, float16,
  SHA-256 `b4578f35...0152f`) from `https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/`.
  128 x 128 RGB in (-1 to 1); 896 boxes, each with six points (eyes, nose, mouth, ears) and a score. About 31 M
  multiply-adds.
- `face-mesh.scface`: MediaPipe Face Mesh (`mediapipe/modules/face_landmark/face_landmark.tflite`, SHA-256
  `1055cb9d...c814`) from the google-ai-edge/mediapipe repository. 192 x 192 RGB in (0 to 1); 468 points and a
  face-or-not score. About 35 M multiply-adds.

- `../src/face_map.h`: where those 468 points sit on a flat face map, and the triangles between them, from MediaPipe's
  canonical face model (`mediapipe/modules/face_geometry/data/canonical_face_model.obj`), made by
  `tools/make_face_map.py`. Only numbers for drawing, not a model that runs.

All by Google, licensed under the [Apache License, Version 2.0](https://www.apache.org/licenses/LICENSE-2.0).
Google's BlazeFace model card gives its fairness check: across five skin tone groups it finds 94.7% to 100% of faces
(98.1% on average). Changes made here: turned into SprigCast's own layer list with `tools/make_facefinder.py`, which folds each
activation and channel padding into the layer before it, reuses working memory, and keeps the weights as float16.
The weights are unchanged.

Remaking them:

    pip install tflite ai-edge-litert numpy
    python native/core/tools/make_facefinder.py blaze_face_short_range.tflite native/core/models/face-detect.scface --check
    python native/core/tools/make_facefinder.py face_landmark.tflite native/core/models/face-mesh.scface --check

`--check` runs the program in numpy and compares it with LiteRT (largest difference 0.00000 for both on
2026-12-23). The files made are the same byte for byte.
