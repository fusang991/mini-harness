"""Run Bash commands with the checkout as their working directory."""

import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT_SECONDS = 60
OUTPUT_LIMIT = 16_000


def bash(workdir: Path, command: str) -> str:
    try:
        import landlockpy
    except ImportError:
        return "Error: Install the dependencies in requirements.txt to enable bash."

    # Launch the sandbox before loading or executing anything from the task repo.
    package_dir = str(Path(landlockpy.__file__).resolve().parent.parent)
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryFile() as output:
        env = {
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": scratch,
            "TMPDIR": scratch,
            "LANG": "C.UTF-8",
        }
        if os.getenv("MADSLOOP_TASK_CONTAINER") == "1":
            env.update({
                "MADSLOOP_TASK_CONTAINER": "1",
                "PATH": os.environ["PATH"],
                "HOME": "/tmp/mads-home",
                "GOMAXPROCS": "2",
                "QT_QPA_PLATFORM": "offscreen",
                "QTWEBENGINE_DISABLE_SANDBOX": "1",
            })
            for name in ("GOPATH", "GOROOT", "VIRTUAL_ENV", "NODE_PATH", "DISPLAY", "PYTEST_ADDOPTS"):
                if name in os.environ:
                    env[name] = os.environ[name]
            if Path("/root/.cache/go-build").is_dir():
                env["GOCACHE"] = "/root/.cache/go-build"
        with subprocess.Popen(
            [sys.executable, "-I", __file__, package_dir, command],
            cwd=workdir, env=env, stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
        ) as proc:
            try:
                code = proc.wait(timeout=TIMEOUT_SECONDS)
                status = f"Exit code: {code}"
            except subprocess.TimeoutExpired:
                status = f"Error: Command timed out after {TIMEOUT_SECONDS}s."
            finally:
                # Stop remaining shell pipelines and ordinary background jobs.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
        output.seek(0)
        data = output.read(OUTPUT_LIMIT + 1)
        text = data[:OUTPUT_LIMIT].decode("utf-8", errors="replace")
        if len(data) > OUTPUT_LIMIT:
            text += "\n[Output truncated]"
        return f"{status}\n{text}"


def launch(command: str) -> None:
    from landlockpy import AccessFS, AccessNet, Ruleset, abi_version

    if abi_version() < 3:
        sys.exit("bash requires Linux Landlock ABI 3 or later.")
    read_exec = AccessFS.READ_DIR | AccessFS.READ_FILE | AccessFS.EXECUTE
    with Ruleset(handled_net=AccessNet.NONE) as rules:
        for directory in ("/usr", "/bin", "/sbin", "/lib", "/lib64"):
            if Path(directory).exists():
                rules.allow_path(directory, read_exec)
        for file in ("/etc/ld.so.cache", "/dev/urandom"):
            if Path(file).exists():
                rules.allow_path(file, AccessFS.READ_FILE)
        rules.allow_path("/dev/null", AccessFS.READ_FILE | AccessFS.WRITE_FILE)
        if os.getenv("MADSLOOP_TASK_CONTAINER") == "1":
            for directory in ("/opt", "/go", "/etc/fonts", "/etc/ssl/certs",
                              "/sys/devices/system/cpu"):
                if Path(directory).is_dir():
                    rules.allow_path(directory, read_exec)
            for file in ("/etc/passwd", "/etc/group", "/etc/localtime", "/etc/nsswitch.conf",
                         "/etc/hosts", "/etc/resolv.conf", "/etc/ssl/openssl.cnf", "/etc/os-release", "/proc/cpuinfo",
                         "/proc/meminfo", "/proc/stat", "/dev/zero", "/dev/random"):
                if Path(file).is_file() or Path(file).is_char_device():
                    rules.allow_path(file, AccessFS.READ_FILE)
            rules.allow_path(os.environ["HOME"], rules.handled_fs)
            if "GOCACHE" in os.environ:
                rules.allow_path(os.environ["GOCACHE"], rules.handled_fs)
        rules.allow_path(Path.cwd(), rules.handled_fs)
        rules.allow_path(os.environ["TMPDIR"], rules.handled_fs)
        rules.restrict()
    os.execl("/bin/bash", "bash", "--noprofile", "--norc", "-c", command)


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    launch(sys.argv[2])
