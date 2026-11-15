@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo ============================================
echo   HWUI-Pro Optional Voice Setup
echo   Python Qwen3-TTS-Fast service (port 8767)
echo ============================================
echo.
echo This is OPTIONAL and separate from setup.bat. It builds an isolated environment in
echo Qwen3-TTS-Fast\venv_v0.5.3 for the Python Qwen3-TTS-Fast service (voice cloning /
echo streaming TTS). It never touches the main HWUI venv.
echo The native qwentts.cpp engine does not use this - see docs\qwentts_cpp_setup.md.
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Install Python 3.11 from python.org first.
    pause
    exit /b 1
)
python -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) else 1)" >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.10 - 3.12 is required for the voice stack ^(3.11 recommended^).
    pause
    exit /b 1
)
if not exist "Qwen3-TTS-Fast\source_v0.5.3\pyproject.toml" (
    echo ERROR: Qwen3-TTS-Fast\source_v0.5.3 is missing. Re-extract the full HWUI package.
    pause
    exit /b 1
)
if not exist "requirements_voice_qwen_fast.txt" (
    echo ERROR: requirements_voice_qwen_fast.txt is missing. Re-extract the full HWUI package.
    pause
    exit /b 1
)
where git >nul 2>&1
if errorlevel 1 echo NOTE: git was not found on PATH. It is not needed for this installer, only for updating sources.

set "VPY=%~dp0Qwen3-TTS-Fast\venv_v0.5.3\Scripts\python.exe"

echo [1/5] Creating the voice virtual environment...
if exist "%VPY%" (
    echo Voice environment already exists - reusing it.
) else (
    python -m venv "Qwen3-TTS-Fast\venv_v0.5.3"
    if errorlevel 1 goto :fail_venv
)
"%VPY%" -m pip install --upgrade pip --quiet --disable-pip-version-check

echo [2/5] Checking PyTorch in the voice environment...
:: A working CUDA PyTorch is kept. The stack was validated on torch 2.10 + cu128, which
:: also carries kernels for RTX 50-series. Set HWUI_CUDA_TAG (e.g. cu126) to override.
"%VPY%" scripts\check_env.py torch
set TORCH_RC=%errorlevel%
if "%TORCH_RC%"=="0" goto :torch_done
if not defined HWUI_CUDA_TAG set "HWUI_CUDA_TAG=cu128"
echo Installing PyTorch (%HWUI_CUDA_TAG%) - this is a large download...
if "%TORCH_RC%"=="3" (
    "%VPY%" -m pip install --upgrade --force-reinstall --no-deps torch torchaudio --index-url https://download.pytorch.org/whl/%HWUI_CUDA_TAG% --disable-pip-version-check
) else (
    "%VPY%" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/%HWUI_CUDA_TAG% --disable-pip-version-check
)
if errorlevel 1 goto :fail_torch
:torch_done

echo [3/5] Installing voice dependencies...
"%VPY%" -m pip install -r requirements_voice_qwen_fast.txt --disable-pip-version-check
if errorlevel 1 goto :fail_deps

echo [4/5] Installing the faster-qwen3-tts library ^(editable, v0.5.3^)...
"%VPY%" -m pip install -e "Qwen3-TTS-Fast\source_v0.5.3" --disable-pip-version-check
if errorlevel 1 goto :fail_deps

echo [5/5] Verifying the voice environment...
"%VPY%" scripts\check_env.py voice-fast
if errorlevel 1 (
    echo.
    echo ERROR: The voice environment is incomplete ^(listed above^). Fix the cause and re-run.
    pause
    exit /b 1
)

:: Model: the service reads a LOCAL copy of Qwen3-TTS-12Hz-0.6B-Base. It is several GB, so it
:: is only downloaded when you confirm. Path follows HWUI_TTS_ROOT / HWUI_QWEN_MODEL_PATH.
if not defined HWUI_TTS_ROOT set "HWUI_TTS_ROOT=C:\HWUI-TTS"
if not defined HWUI_QWEN_MODEL_PATH set "HWUI_QWEN_MODEL_PATH=%HWUI_TTS_ROOT%\Qwen3-TTS\models\Qwen\Qwen3-TTS-12Hz-0.6B-Base"
echo.
if exist "%HWUI_QWEN_MODEL_PATH%\config.json" (
    echo Model found: %HWUI_QWEN_MODEL_PATH%
    goto :model_done
)
echo Model not found at: %HWUI_QWEN_MODEL_PATH%
set "DL="
set /p DL=Download Qwen/Qwen3-TTS-12Hz-0.6B-Base there now ^(several GB^)? [y/N]:
if /i not "%DL%"=="y" (
    echo Skipped. Download it later with:
    echo   "%VPY%" -c "from huggingface_hub import snapshot_download as s; s('Qwen/Qwen3-TTS-12Hz-0.6B-Base', local_dir=r'%HWUI_QWEN_MODEL_PATH%')"
    goto :model_done
)
"%VPY%" -c "import os; from huggingface_hub import snapshot_download as s; s('Qwen/Qwen3-TTS-12Hz-0.6B-Base', local_dir=os.environ['HWUI_QWEN_MODEL_PATH'])"
if errorlevel 1 (
    echo WARNING: Model download failed. Re-run this script or download it manually.
)
:model_done

echo.
where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo NOTE: FFmpeg is not on PATH. Voice Forge speed control needs the FULL build
    echo       ^(includes Rubber Band^): winget install --id Gyan.FFmpeg
) else (
    ffmpeg -hide_banner -filters 2>nul | findstr /c:"rubberband" >nul
    if errorlevel 1 echo NOTE: FFmpeg has no Rubber Band filter - install the full build: winget install --id Gyan.FFmpeg
)
echo.
echo ============================================
echo   Voice setup complete.
echo   Start the service with Qwen3-TTS-Fast\start_fast_v0.5.3.bat
echo.
echo   Not installable by script ^(manual prerequisites^):
echo     - NVIDIA driver with CUDA 12.8+ support
echo     - FFmpeg full build on PATH ^(Voice Forge speed control; Whisper audio loading^)
echo     - Native qwentts.cpp: Git, CMake, VS 2022 C++ Build Tools, CUDA toolkit
echo       ^(docs\qwentts_cpp_setup.md^) and its GGUF models
echo     - F5 / Chatterbox / XTTS / Kokoro / OmniVoice servers: separate installs
echo ============================================
pause
exit /b 0

:fail_venv
echo.
echo ERROR: Could not create the voice virtual environment.
echo If a previous run was interrupted, delete Qwen3-TTS-Fast\venv_v0.5.3 and run again.
pause
exit /b 1

:fail_torch
echo.
echo ERROR: PyTorch installation failed ^(see the pip output above^).
pause
exit /b 1

:fail_deps
echo.
echo ERROR: Installing voice dependencies failed ^(see the pip output above^).
pause
exit /b 1
