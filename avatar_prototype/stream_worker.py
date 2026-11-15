"""Experimental local stdio frame worker; not connected to HWUI.

Run from the prototype's isolated Python. Input and output are JSON lines.
This research worker accepts trusted local paths and is not an HTTP service.
"""
import base64
import contextlib
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import wave

PROCESS_STARTED = time.monotonic()
ROOT = Path(__file__).resolve().parent
UPSTREAM = ROOT / 'MuseTalk'
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                  HWUI_AVATAR_PREPROCESS_CPU='1')
os.chdir(UPSTREAM)
sys.path.insert(0, str(UPSTREAM))

out = sys.stdout
sys.stdout = sys.stderr  # upstream prints progress; keep protocol stdout clean


def emit(value):
    print(json.dumps(value, separators=(',', ':')), file=out, flush=True)


def read_commands(commands, cancelled):
    for line in sys.stdin:
        try:
            command = json.loads(line)
            if command.get('type') == 'cancel':
                ident = command.get('id')
                if isinstance(ident, str) and len(ident) <= 64 and len(cancelled) < 16:
                    cancelled.add(ident)
            else:
                try:
                    commands.put_nowait(command)
                except queue.Full:
                    emit({'type': 'error', 'id': command.get('id'), 'error': 'Worker queue full'})
        except (ValueError, AttributeError):
            emit({'type': 'error', 'error': 'Invalid command'})
    commands.put({'type': 'shutdown'})


def main():
    from gpu_admission import check_gpu_free
    admission = check_gpu_free()
    if not admission['allowed']:
        raise RuntimeError(f"{admission['reason']} (free: {admission['free_mib']} MiB; "
                           f"required: {admission['minimum_mib']} MiB)")
    import copy
    import cv2
    import numpy as np
    import torch
    from transformers import WhisperModel
    from musetalk.utils.utils import datagen, load_all_model
    from musetalk.utils.audio_processor import AudioProcessor
    from musetalk.utils.blending import get_image_blending
    from scripts import realtime_inference as rt
    from types import SimpleNamespace

    started = time.monotonic()
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA unavailable')
    device = torch.device('cuda:0')
    vae, unet, pe = load_all_model(unet_model_path='models/musetalkV15/unet.pth',
                                   vae_type='sd-vae', unet_config='models/musetalkV15/musetalk.json', device=device)
    pe = pe.half().to(device)
    vae.vae = vae.vae.half().to(device)
    unet.model = unet.model.half().to(device)
    dtype = unet.model.dtype
    processor = AudioProcessor(feature_extractor_path='models/whisper')
    whisper = WhisperModel.from_pretrained('models/whisper', local_files_only=True).to(device=device, dtype=dtype).eval()
    whisper.requires_grad_(False)
    timestep = torch.tensor([0], device=device)
    rt.args = SimpleNamespace(version='v15')
    emit({'type': 'ready', 'startup_seconds': time.monotonic() - PROCESS_STARTED,
          'model_load_seconds': time.monotonic() - started,
          'vram_reserved_mib': torch.cuda.memory_reserved() / 1048576})
    commands, cancelled = queue.Queue(maxsize=2), set()
    threading.Thread(target=read_commands, args=(commands, cancelled), daemon=True).start()
    avatar = None
    while True:
        command = commands.get()
        kind, ident = command.get('type'), command.get('id')
        if kind == 'shutdown':
            return
        try:
            if kind == 'warmup':
                begin = time.monotonic()
                warmup_path = str(ROOT / 'runs' / f'.warmup-{os.getpid()}.wav')
                try:
                    with wave.open(warmup_path, 'wb') as f:
                        # Qwen3-TTS WAVs use 24 kHz. Warm librosa's resampler as
                        # well as Whisper before accepting the first sentence.
                        f.setnchannels(1); f.setsampwidth(2); f.setframerate(24000)
                        f.writeframes(b'\0\0' * 12000)
                    with torch.no_grad():
                        features, length = processor.get_audio_feature(warmup_path, weight_dtype=dtype)
                        processor.get_whisper_chunk(features, device, dtype, whisper, length, fps=15,
                                                    audio_padding_length_left=2, audio_padding_length_right=2)
                    emit({'type':'warmed', 'id':ident, 'seconds':time.monotonic()-begin})
                finally:
                    os.unlink(warmup_path)
            elif kind == 'load':
                name = command['avatar_id']
                if not isinstance(name, str) or not name.startswith('avatar_') or not name[7:].isalnum():
                    raise ValueError('Invalid avatar ID')
                if not (UPSTREAM / 'results/v15/avatars' / name / 'hwui_prepared.ok').is_file():
                    raise ValueError('Prepared avatar cache unavailable')
                begin = time.monotonic()
                avatar = rt.Avatar(name, '', 0, 4, False)
                emit({'type': 'loaded', 'id': ident, 'seconds': time.monotonic()-begin})
            elif kind == 'render':
                if avatar is None:
                    raise ValueError('Load an avatar first')
                begin = time.monotonic()
                audio = str(Path(command['audio']).resolve(strict=True))
                fps = 15
                with torch.no_grad():
                    features, length = processor.get_audio_feature(audio, weight_dtype=dtype)
                    chunks = processor.get_whisper_chunk(features, device, dtype, whisper, length, fps=fps,
                                                         audio_padding_length_left=2, audio_padding_length_right=2)
                    feature_seconds = time.monotonic()-begin
                    index = 0
                    for audio_batch, latent_batch in datagen(chunks, avatar.input_latent_list_cycle, 4):
                        if ident in cancelled:
                            break
                        pred = unet.model(latent_batch.to(device=device, dtype=dtype), timestep,
                                          encoder_hidden_states=pe(audio_batch.to(device))).sample
                        frames = vae.decode_latents(pred.to(device=device, dtype=vae.vae.dtype))
                        for result in frames:
                            pos = index % len(avatar.frame_list_cycle)
                            bbox = avatar.coord_list_cycle[pos]
                            x1, y1, x2, y2 = bbox
                            face = cv2.resize(result.astype(np.uint8), (x2-x1, y2-y1))
                            frame = get_image_blending(copy.deepcopy(avatar.frame_list_cycle[pos]), face, bbox,
                                                       avatar.mask_list_cycle[pos], avatar.mask_coords_list_cycle[pos])
                            ok, encoded = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                            if not ok:
                                raise ValueError('Frame encoding failed')
                            emit({'type':'frame', 'id':ident, 'index':index, 'time':index/fps,
                                  'jpeg':base64.b64encode(encoded).decode('ascii')})
                            index += 1
                emit({'type':'done', 'id':ident, 'frames':index, 'cancelled':ident in cancelled,
                      'feature_seconds':feature_seconds, 'seconds':time.monotonic()-begin,
                      'vram_peak_reserved_mib':torch.cuda.max_memory_reserved()/1048576})
                cancelled.discard(ident)
            else:
                raise ValueError('Unknown command')
        except Exception as exc:
            emit({'type':'error', 'id':ident, 'error':str(exc)})


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        emit({'type':'fatal', 'error':str(exc)})
        raise
