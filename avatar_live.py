"""Optional local MuseTalk bridge. The isolated installation is never imported."""
import atexit
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import time
import wave

ROOT = Path(__file__).resolve().parent
PROTOTYPE = ROOT / 'avatar_prototype'
PYTHON = PROTOTYPE / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
UPSTREAM = PROTOTYPE / 'MuseTalk'
WORKER = PROTOTYPE / 'stream_worker.py'


def cache_id(video, start, duration):
    rev = subprocess.run(['git', '-C', str(UPSTREAM), 'rev-parse', 'HEAD'],
                         capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    digest = hashlib.sha256()
    with open(video, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    digest.update(rev.encode() + b'v15-bbox0-margin10-jaw')
    digest.update(f'video:{start}:{duration}:15'.encode())
    return 'avatar_' + digest.hexdigest()[:20]


def validate_wav(data):
    import io
    if not 44 < len(data) <= 8 * 1024 * 1024:
        raise ValueError('WAV size outside supported range')
    try:
        with wave.open(io.BytesIO(data), 'rb') as wav:
            duration = wav.getnframes() / wav.getframerate()
            if wav.getcomptype() != 'NONE' or wav.getnchannels() not in (1, 2) or not 0 < duration <= 30:
                raise ValueError('Unsupported WAV')
    except (wave.Error, EOFError, ZeroDivisionError) as exc:
        raise ValueError('Invalid PCM WAV') from exc


class LiveWorker:
    def __init__(self):
        self.lock = threading.RLock()
        self.lifecycle_lock = threading.RLock()
        self.process = None
        self.owner = None
        self.key = None
        self.state = 'off'
        self.error = ''
        self.frames = deque(maxlen=60)
        self.job = None
        self.job_done = False
        self.cancelled = False
        self.audio_path = None
        self.epoch = 0
        self.last_metrics = None
        self.job_started = 0
        self.last_seen = time.monotonic()

    def _send(self, command):
        self.process.stdin.write(json.dumps(command) + '\n')
        self.process.stdin.flush()

    def stop(self, token=None):
        with self.lifecycle_lock:
            return self._stop(token)

    def _stop(self, token=None):
        with self.lock:
            if token is not None and token != self.owner: return False
            self.epoch += 1
            proc, self.process = self.process, None
            self.state = 'off'; self.owner = self.key = self.job = None
            self.frames.clear()
            path, self.audio_path = self.audio_path, None
        if proc:
            try: proc.terminate(); proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try: proc.kill(); proc.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired): pass
            try: os.unlink(PROTOTYPE / 'runs' / f'.warmup-{proc.pid}.wav')
            except OSError: pass
        if path:
            try: os.unlink(path)
            except OSError: pass
        return True

    def start(self, key, video, trim):
        with self.lifecycle_lock:
            return self._start(key, video, trim)

    def _start(self, key, video, trim):
        self.stop()
        if not PYTHON.is_file() or not WORKER.is_file():
            raise ValueError('MuseTalk isolated installation is unavailable')
        from avatar_prototype.gpu_admission import check_gpu_free
        admission = check_gpu_free()
        if not admission['allowed']:
            raise ValueError(f"{admission['reason']} (free: {admission['free_mib']} MiB; "
                             f"required: {admission['minimum_mib']} MiB)")
        start = float(trim['start'])
        if start == 0: start = 0  # run.py's default zero is an integer in cache keys
        duration = min(4.6, float(trim['end']) - start)
        name = cache_id(video, start, duration)
        if not (UPSTREAM / 'results/v15/avatars' / name / 'hwui_prepared.ok').is_file():
            raise ValueError('This video segment has not been prepared for MuseTalk')
        with self.lock:
            token = secrets.token_urlsafe(24)
            self.owner, self.key, self.state, self.error = token, key, 'starting', ''
            self.last_seen = time.monotonic()
            self.epoch += 1; epoch = self.epoch
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            self.process = subprocess.Popen([str(PYTHON), '-u', str(WORKER)], cwd=str(PROTOTYPE),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding='utf-8', bufsize=1, creationflags=flags)
            proc = self.process
        threading.Thread(target=self._read, args=(proc, epoch, name), daemon=True).start()
        threading.Thread(target=self._watch, args=(proc, epoch), daemon=True).start()
        return token

    def _watch(self, proc, epoch):
        started = time.monotonic()
        while proc.poll() is None:
            time.sleep(2)
            with self.lock:
                if self.epoch != epoch: return
                reason = ''
                if self.state in ('starting', 'warming', 'loading avatar') and time.monotonic() - started > 120:
                    reason = 'MuseTalk startup timed out'
                if self.job and not self.job_done and time.monotonic() - self.job_started > 45:
                    reason = 'MuseTalk inference timed out'
                if time.monotonic() - self.last_seen > 30:
                    reason = 'Avatar session expired'
            try:
                free = subprocess.run(['nvidia-smi', '--id=0', '--query-gpu=memory.free', '--format=csv,noheader,nounits'],
                    capture_output=True, text=True, check=True, timeout=3,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if int(free.stdout.strip()) < 512: reason = 'GPU memory is exhausted'
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            if reason:
                with self.lock:
                    if self.epoch != epoch: return
                    self.state = 'error'; self.error = reason
                try: proc.terminate()
                except OSError: pass
                return

    def _read(self, proc, epoch, name):
        try:
            for line in proc.stdout:
                item = json.loads(line)
                if item.get('type') == 'frame':
                    # Backpressure preserves future frames while keeping memory
                    # bounded. Cancellation and session expiry unblock it.
                    while True:
                        with self.lock:
                            if self.epoch != epoch or self.state in ('off', 'error'):
                                return
                            if item.get('id') != self.job or self.cancelled:
                                break
                            if len(self.frames) < self.frames.maxlen:
                                self.frames.append((item['time'], item['jpeg']))
                                break
                        time.sleep(.01)
                    continue
                with self.lock:
                    if self.epoch != epoch: break
                    kind = item.get('type')
                    if kind == 'ready':
                        self.state = 'warming'; self._send({'type':'warmup', 'id':'warmup'})
                    elif kind == 'warmed':
                        self.state = 'loading avatar'; self._send({'type':'load', 'id':'load', 'avatar_id':name})
                    elif kind == 'loaded': self.state = 'ready'
                    elif kind == 'done' and item.get('id') == self.job:
                        self.last_metrics = {k:item.get(k) for k in ('frames', 'seconds', 'feature_seconds', 'vram_peak_reserved_mib')}
                        self.job_done = True; self._remove_audio()
                        if self.cancelled: self.job = None
                    elif kind in ('fatal', 'error'):
                        self.error = str(item.get('error', 'Worker error'))[:300]; self.state = 'error'
                        self._remove_audio()
                        try: proc.terminate()
                        except OSError: pass
                        break
        except (OSError, ValueError, KeyError, BrokenPipeError):
            pass
        finally:
            with self.lock:
                if self.epoch == epoch and self.state != 'off':
                    if self.state != 'error': self.error = 'MuseTalk worker stopped unexpectedly'
                    self.state = 'error'; self._remove_audio()

    def _remove_audio(self):
        path, self.audio_path = self.audio_path, None
        if path:
            try: os.unlink(path)
            except OSError: pass

    def status(self, token):
        with self.lock:
            if not token or token != self.owner: raise PermissionError()
            self.last_seen = time.monotonic()
            return {'state':self.state, 'error':self.error, 'last_metrics':self.last_metrics}

    def render(self, token, key, data):
        validate_wav(data)
        with self.lock:
            if token != self.owner or key != self.key: raise PermissionError()
            self.last_seen = time.monotonic()
            if self.state != 'ready' or self.job is not None: raise RuntimeError('Worker busy or not ready')
            fd, path = tempfile.mkstemp(suffix='.wav', dir=str(PROTOTYPE / 'runs'))
            with os.fdopen(fd, 'wb') as f: f.write(data)
            self.audio_path = path; self.job = secrets.token_hex(12); self.frames.clear()
            self.job_done = False; self.cancelled = False; self.job_started = time.monotonic()
            try: self._send({'type':'render', 'id':self.job, 'audio':path})
            except Exception:
                self.job = None; self._remove_audio(); raise
            return self.job

    def frame(self, token, job, now):
        with self.lock:
            if token != self.owner or job != self.job: raise PermissionError()
            self.last_seen = time.monotonic()
            candidate = None
            while self.frames and self.frames[0][0] <= now:
                candidate = self.frames.popleft()
            return candidate if candidate and now - candidate[0] <= 0.2 else None

    def cancel(self, token, job):
        with self.lock:
            if token != self.owner or job != self.job: return
            if not self.job_done:
                try: self._send({'type':'cancel', 'id':job})
                except (OSError, BrokenPipeError): pass
            self.cancelled = True; self.frames.clear()
            if self.job_done: self.job = None
            # The worker may still be reading this WAV. It is removed when the
            # cancelled job reports completion or the worker exits.


worker = LiveWorker()
atexit.register(worker.stop)
