"""Conservative, read-only CUDA memory admission check for the prototype."""
import subprocess

# A previous Aria worker run reserved 7554 MiB. Leave approximately 2 GiB for
# the display, other allocations and imperfect device-wide accounting.
MIN_FREE_MIB = 9602


def check_gpu_free(run=subprocess.run, minimum_mib=MIN_FREE_MIB):
    try:
        result = run(['nvidia-smi', '--id=0', '--query-gpu=memory.free',
                      '--format=csv,noheader,nounits'], capture_output=True,
                     text=True, check=True, timeout=5,
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        lines = result.stdout.strip().splitlines()
        if len(lines) != 1:
            raise ValueError('unexpected GPU count')
        free = int(lines[0].strip())
        if free < 0:
            raise ValueError('invalid GPU memory')
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'allowed': False, 'free_mib': None, 'minimum_mib': minimum_mib,
                'reason': 'GPU free memory could not be verified'}
    return {'allowed': free >= minimum_mib, 'free_mib': free,
            'minimum_mib': minimum_mib,
            'reason': 'ready' if free >= minimum_mib else 'insufficient free GPU memory'}


if __name__ == '__main__':
    import json
    result = check_gpu_free()
    print(json.dumps(result))
    raise SystemExit(0 if result['allowed'] else 1)
