# OpenKeyScan / KeyNet

The local Q.mp3 key estimator uses the OpenKeyScan KeyNet architecture and
`openkeyscan2.pt` and `keynet.pt`, from the MIT-licensed
[OpenKeyScan repository](https://github.com/rekordcloud/openkeyscan-analyzer/tree/6a2915f43b3bf2c825ddf508e2a703ffd4df8fb6).
The build verifies both SHA-256 digests. No user audio is sent to the checkpoint host.

The S-KEY research-only weights are not installed or used by this build.

## OpenKeyScan MIT notice

MIT License

Copyright (c) 2025 Alexander Sommer

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
