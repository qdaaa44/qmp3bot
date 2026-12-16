# Third-party model notice: S-KEY

Q.mp3 includes an optional shadow key-estimation experiment based on Deezer's S-KEY model.

- Upstream implementation: https://github.com/deezer/skey
- Paper: Yuexuan Kong et al., “S-KEY: Self-supervised Learning of Major and Minor Keys from Audio”, ICASSP 2025, DOI: 10.1109/ICASSP49660.2025.10890222.
- The ONNX file is a community conversion of the upstream pretrained checkpoint: https://huggingface.co/aaatmy/skey-onnx
- The ONNX artifact is pinned by SHA-256 in the Dockerfile and is run locally by ONNX Runtime; user audio is not sent to the model host.

Important: the upstream S-KEY README states that the pretrained weights may be used only for non-commercial research purposes. The model weights are not covered by the repository's MIT code license. Do not use this model in a monetized or other commercial Q.mp3 deployment without obtaining permission from the rights holder. The shadow prediction is diagnostic only and does not replace the public key result.
