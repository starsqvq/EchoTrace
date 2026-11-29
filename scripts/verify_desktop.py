"""Smoke-test the actual packaged Electron application using an empty data root."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--exe', type=Path, default=ROOT / 'dist' / 'desktop' / 'win-unpacked' / 'EchoTrace.exe')
    parser.add_argument('--diagnostic-no-sandbox', action='store_true',
                        help='Diagnostic only for restricted automation hosts; does not validate normal sandboxed launch')
    args = parser.parse_args()
    output = ROOT / 'web' / '.build-tmp' / f'desktop-smoke-{time.time_ns()}'
    output.mkdir(parents=True)
    env = {**os.environ, 'ECHOTRACE_DESKTOP_TEST_ROOT': str(output),
           'TEMP': str(output), 'TMP': str(output), 'ELECTRON_ENABLE_LOGGING': '1'}
    # Codex itself may be an Electron app; this variable must not turn our binary into Node.
    env.pop('ELECTRON_RUN_AS_NODE', None)
    command = [str(args.exe.resolve())]
    if args.diagnostic_no_sandbox:
        command.append('--no-sandbox')
    process = subprocess.Popen(command, cwd=output, env=env,
                               creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        stdout, stderr = process.communicate(timeout=120)
        assert process.returncode == 0, {'exit': process.returncode, 'output': str(output),
                                        'stderr': stderr.decode('utf-8', errors='replace')[-4000:],
                                        'stdout': stdout.decode('utf-8', errors='replace')[-2000:]}
        result_file = output / 'smoke-result.json'
        assert result_file.exists(), (output / 'logs' / 'desktop.log').read_text(encoding='utf-8')
        result = json.loads(result_file.read_text(encoding='utf-8'))
        assert result['health'] == 'ok' and result['contacts'] == 0 and result['packaged'] is True, result
        assert result['rendered'] and result['vectors'], result
        import psutil
        deadline = time.monotonic() + 10
        while psutil.pid_exists(result['backendPid']) and time.monotonic() < deadline:
            time.sleep(.1)
        assert not psutil.pid_exists(result['backendPid']), 'Backend was orphaned after window exit'
        print(json.dumps({'passed': True, 'diagnostic_no_sandbox': args.diagnostic_no_sandbox,
                          'exe': str(args.exe), 'result': result, 'output': str(output)}, ensure_ascii=False))
    finally:
        if process.poll() is None:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)


if __name__ == '__main__':
    main()
