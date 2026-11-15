# Native Qwen3-TTS backend

The `qwen-fast` HWUI engine key launches qwentts.cpp with a 0.6B Base Q8 or Q4 talker and the Q8 tokenizer on port 8767. Voice selection, streaming playback, and the shared WAV/TXT voice library remain unchanged. The former `Qwen3-TTS-Fast` Python source stays in the build as a fallback. The experimental 1.7B option has been removed; a previously saved selection is treated as disabled until another engine is selected and saved.

## Windows CUDA setup

Prerequisites are Git, CMake, Visual Studio 2022 C++ Build Tools, the NVIDIA CUDA toolkit, and Hugging Face CLI (`huggingface-cli`). Set `HWUI_BUILD` to the build being configured, then run these commands in a Developer PowerShell for Visual Studio 2022:

```powershell
$HWUI_BUILD = "D:\path\to\your\HWUI-build"
Set-Location $HWUI_BUILD
git clone --recurse-submodules https://github.com/ServeurpersoCom/qwentts.cpp.git qwentts.cpp
Set-Location .\qwentts.cpp
if (Test-Path .\build) { Remove-Item -LiteralPath .\build -Recurse -Force }
cmake -S . -B build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120a-real "-DCUDAToolkit_ROOT=$env:CUDA_PATH_V13_0"
cmake --build build --config Release -j $env:NUMBER_OF_PROCESSORS
New-Item -ItemType Directory -Force .\models
huggingface-cli download Serveurperso/Qwen3-TTS-GGUF qwen-talker-0.6b-base-Q8_0.gguf qwen-tokenizer-12hz-Q8_0.gguf --local-dir .\models
```

The CUDA setting above is the RTX 5060 Ti / Blackwell target used by this build. It produces `compute_120a` / `sm_120a` code and avoids CUDA 13's unsupported legacy architecture list.

The HWUI wrapper checks the two Windows CMake output locations used by qwentts.cpp: `qwentts.cpp\build\Release\tts-server.exe` and `qwentts.cpp\build\tts-server.exe`. If the executable or models live elsewhere, add these keys to ignored `tts_paths.local.json`:

```json
{
  "HWUI_QWENTTS_SERVER_EXE": "D:\\qwentts.cpp\\build\\Release\\tts-server.exe",
  "HWUI_QWENTTS_MODELS_DIR": "D:\\qwentts.cpp\\models",
  "HWUI_QWENTTS_VOICES_DIR": "I:\\F5-TTS\\F5-TTS"
}
```

Place `qwen-talker-0.6b-base-Q8_0.gguf` and `qwen-tokenizer-12hz-Q8_0.gguf` in `qwentts.cpp\models`, select `Qwen3-TTS Native 0.6B Q8 (Streaming)` in Settings, save, then restart the HWUI Launcher. Startup, model-load errors, health readiness, CUDA backend selection, and shutdown are recorded in `HWUI-Launcher\electron-flask.log`; backend stdout/stderr is captured there too. `/api/tts/status` reports the active backend health and Q8 quantization.

For another HWUI build, copy the packaged native executables/DLLs but keep multi-GB models and voices outside the archive. Point that build's `tts_paths` user-config section (or environment) at its model and voice locations with `HWUI_QWENTTS_MODELS_DIR` and `HWUI_QWENTTS_VOICES_DIR`. No path falls back to the Dev checkout, so a copied build cannot silently depend on Dev remaining installed.

## Reusing voices and pre-encoding Sol

HWUI scans the same configured WAV voice directory used by Qwen Fast unless `HWUI_QWENTTS_VOICES_DIR` overrides it. A matching `.txt` transcript enables qwentts.cpp ICL cloning. With no transcript, qwentts.cpp uses x-vector-only cloning.

The first request for a voice registers it from the WAV/TXT pair in the native server's in-memory registry; every later request in that server lifetime reuses the extracted voice. Fresh `.spk` and `.rvq` sidecars are preferred when present. If the WAV or transcript is newer than either sidecar, HWUI invalidates the sidecars and registers from the updated WAV/TXT instead. To skip extraction after each server restart, create sidecars next to the WAV:

```powershell
$HWUI_BUILD = "D:\path\to\your\HWUI-build"
$VOICE_WAV = "D:\path\to\voices\Sol_American_Female.wav"
Set-Location (Join-Path $HWUI_BUILD "qwentts.cpp")
.\build\Release\qwen-codec.exe --model .\models\qwen-tokenizer-12hz-Q8_0.gguf --talker .\models\qwen-talker-0.6b-base-Q8_0.gguf -i $VOICE_WAV
```

Use the matching tokenizer/talker quantization when pre-encoding. The command writes `Sol_American_Female.spk` and `Sol_American_Female.rvq` beside the WAV. HWUI detects and uploads those compact latents automatically.

## Controlled A/B procedure

Use the same Sol WAV/TXT, test text, unloaded LLM state, and GPU power state for every run. Reboot or wait for the GPU to return to its idle memory level between backend/quantization changes.

1. Select Qwen3-TTS Fast, restart the launcher, and time from the launcher spawn log line until its status endpoint becomes online. Record `nvidia-smi --query-gpu=timestamp,memory.used,memory.free --format=csv` before startup and after warmup.
2. Run one discarded warmup, then five measured generations through HWUI. The script saves every WAV and samples total NVIDIA VRAM every 200 ms while requests run:

   ```powershell
   python .\scripts\benchmark_tts_backend.py --label qwen-fast --voice Sol_American_Female --runs 5 --text "The same fixed Sol evaluation paragraph goes here."
   ```

3. Repeat with the other 0.6B talker quantization. Record the same idle/resident/peak VRAM readings and launcher spawn-to-health startup interval for each.
4. Keep the generated WAVs for a blind listening test. Randomize filenames, level-match without changing tempo, and score identity similarity, timbre, accent, prosody, artifacts, and overall preference from 1 to 5. Include at least one neutral paragraph, one emotional paragraph, and one dialogue-heavy paragraph.
5. Compare median generation seconds, median RTF, first VRAM sample, and peak VRAM from the script. RTF below 1.0 is faster than real time. Compare both absolute resident VRAM and incremental TTS VRAM over the same idle baseline. `nvidia-smi` readings are whole-GPU values, so no unrelated GPU process may change between runs.

For the final Ministral coexistence check, repeat only the winning TTS configuration with the same Ministral model/settings loaded, and compare available VRAM plus both LLM and TTS latency against the Fast baseline. Do not change LLM offload, context, KV cache, or sampling settings between runs.

## Offline-tested prosody stages and controlled listening test

The HWUI adapter has two independent environment switches, both enabled by default:

- `HWUI_QWEN_ICL_TRAILING_SILENCE=0` disables Stage 1; `1` enables it.
  ICL WAV payloads gain half a second of zero samples at their original sample rate,
  in memory, without gain changes. Source WAV/TXT/SPK/RVQ files are never rewritten.
  Unknown legacy sidecars are bypassed for ICL, and a local ICL voice already in
  the server registry is refreshed once per HWUI process/reference revision.
  X-vector-only references retain their original audio and sidecar policy.
- `HWUI_VOICE_FORGE_SENTENCE_PACING=0` disables Stage 2; `1` enables it.
  Voice Forge single-voice and blend requests longer than 320 characters are grouped
  at conservative sentence boundaries near that size. Punctuation and internal
  whitespace survive. No comma pauses or synthetic gaps are inserted. PCM chunks
  are joined before the existing pitch-preserving speed adjustment is applied once.

The native Voice Forge limit remains 512 generated frames (about 40.96 seconds);
qwen-fast also has 768 talker positions. ICL consumes reference codec frames plus
10 prompt positions, including the new zero tail. Budget diagnostics compute
`floor(ceil(24000 * (source_frames + floor(source_rate / 2)) / source_rate) / 1920)`
reference frames when Stage 1 is enabled. A long single sentence, ambiguous sentence
boundary or unusually long reference can still exhaust the native limit. Stage 2
does not force a split at commas or arbitrarily raise the token limit. Sampling
defaults and expression/seed/blend controls are unchanged. A fixed seed is reused
for each chunk; chunked and unchunked synthesis are different random trajectories.

Run the following only when a Dev restart and GPU listening test are authorised.
These commands are instructions, not part of the offline verification:

1. Use qwen-fast with the same model and quantization throughout. Close the existing
   Dev HWUI process cleanly. In PowerShell, start Dev with the desired row below:

   ```powershell
   Set-Location I:\HWUI-Pro-Dev-build
   $env:HWUI_QWEN_ICL_TRAILING_SILENCE = '0'
   $env:HWUI_VOICE_FORGE_SENTENCE_PACING = '0'
   & .\venv\Scripts\python.exe .\app.py
   ```

   | Export name | Reference switch | Pacing switch |
   |---|---|---|
   | baseline.wav | 0 | 0 |
   | reference-only.wav | 1 | 0 |
   | pacing-only.wav | 0 | 1 |
   | both.wav | 1 | 1 |

   Stop only this Dev process between rows, change the two variables, and rerun the
   final command. The switches are read at import time. Do not run simultaneous
   A/B clients against the same voice registry. No native rebuild is needed.
2. Open Dev's Configuration > Voice Forge. Select single Voice A. For the cleanest
   comparison, upload the same original WAV on every run and enter exactly the
   same matching transcript. This uses a temporary registration, avoiding any
   legacy sidecar difference in the baseline. Keep Seed **42**, Expression **0.80**,
   Speed **1.00**, language and all other settings identical. Do not leave seed blank.
3. Paste exactly this text for every row (it is long enough to exercise Stage 2):

   ```text
   Dr. Morgan checked the clock and smiled. The train was due at 3.14, but there was still time to finish the conversation. "Are you sure this is the right platform?" she asked. James looked down the empty track, then folded the letter carefully and put it away. He had expected a difficult goodbye; instead, they stood together in a comfortable silence. "Yes, this is the place," he said. "And when you come back, I will be waiting here." She laughed softly, picked up her bag, and walked towards the lights.
   ```

4. Generate once and use **Save Voice To...** to export each named WAV into a
   listening-test folder inside Dev. Do not overwrite a reference or use **Save
   to HWUI Voice Folder**. Compare baseline/reference-only for Stage 1,
   baseline/pacing-only for Stage 2, and reference-only/both for their interaction.
   Listen for borrowed ending phonemes, sentence-final contours, question intonation,
   natural joins, voice identity and complete delivery of the text. Do not infer
   audio quality from offline tests. Repeat all four rows with seed 12345 if desired.
5. Separately repeat reference-only with an existing named ICL voice to check the
   legacy-registration/sidecar path. Repeat pacing-only/both with the same two voices
   at a fixed 50/50 blend if testing blends; do not compare a blend with a single voice.
   For speed/expression regression, repeat matching pairs at speed 1.10/expression
   0.90, changing neither within a pair. Export promptly: only eight results are cached.
6. Remove the process environment overrides when finished:

   ```powershell
   Remove-Item Env:HWUI_QWEN_ICL_TRAILING_SILENCE
   Remove-Item Env:HWUI_VOICE_FORGE_SENTENCE_PACING
   ```

Offline checks (all native HTTP calls mocked; temporary voice fixtures only):

```powershell
& .\venv\Scripts\python.exe -m unittest tests.test_qwen_prosody tests.test_voice_forge_blend_relay tests.test_voice_forge_text_persistence tests.test_qwentts_cpp_integration
```

Upstream contracts used by this integration:

- https://github.com/ServeurpersoCom/qwentts.cpp
- https://github.com/ServeurpersoCom/qwentts.cpp/blob/master/docs/ARCHITECTURE.md
- https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/tree/main
