# Third-party notices

tastecut is MIT-licensed (see `LICENSE`). It includes or adapts the following work.

## Herk Edit Kit

`tools/speech_flubs.py` adapts the speech-flub detector of the [HyperFrames student kit](https://github.com/nateherkai/hyperframes-student-kit) to French.

```
MIT License

Copyright (c) 2026 Nate Herk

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
```

## Jost

The caption font in `tools/templates/fonts/` is [Jost](https://github.com/indestructible-type/Jost), under the SIL Open Font License 1.1 (`tools/templates/fonts/jost-OFL.txt`).

## Loaded at render time, not included

- [GSAP](https://gsap.com), pinned to 3.14.2 and loaded from jsDelivr by `tools/templates/edit.html`.
- [HyperFrames](https://hyperframes.heygen.com), pinned in `tools/templates/hyperframes-version.txt` and fetched by `npx`.
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and its models, installed by `setup.sh`.
