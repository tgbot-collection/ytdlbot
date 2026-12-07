import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import redis
from celery import Celery

with tempfile.TemporaryDirectory() as directory:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    url = f"redis://127.0.0.1:{port}/0"
    Path(directory, "route_probe.py").write_text(
        """from celery import Celery\nimport os\napp = Celery('probe', broker=os.environ['PROBE_REDIS'], backend=os.environ['PROBE_REDIS'])\n@app.task(bind=True, name='probe.ident')\ndef ident(self): return self.request.hostname\n"""
    )
    env = dict(os.environ, PROBE_REDIS=url, PYTHONPATH=directory)
    processes = [
        subprocess.Popen(
            ["redis-server", "--port", str(port), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    ]
    try:
        db = redis.Redis.from_url(url)
        for _ in range(100):
            try:
                db.ping()
                break
            except redis.ConnectionError:
                time.sleep(0.05)
        else:
            raise RuntimeError("redis startup failed")
        for name in ["alpha", "beta"]:
            processes.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "celery",
                        "-A",
                        "route_probe:app",
                        "worker",
                        "-P",
                        "solo",
                        "-c",
                        "1",
                        "-Q",
                        name,
                        "-n",
                        name + "@localhost",
                        "--loglevel=WARNING",
                    ],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
        app = Celery("probe", broker=url, backend=url)
        results = [app.send_task("probe.ident", queue=name) for name in ["alpha", "beta"]]
        values = [result.get(timeout=30) for result in results]
        assert values == ["alpha@localhost", "beta@localhost"], values
        print("Two solo Celery workers consumed only their configured queues:", ", ".join(values))
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in reversed(processes):
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
