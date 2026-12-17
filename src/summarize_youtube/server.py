"""llama-server discovery, health wait, optional start/stop."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
from pathlib import Path

import requests

from summarize_me_this_text.vram_guard import VramGuard

DEFAULT_PORTS = (8000, 8080)
DEFAULT_MODEL = Path("~/llama.cpp/models/LLMs/OpenBMB/MiniCPM5-15B-A2.5B-Q4_K_M.gguf").expanduser()
DEFAULT_BINARY = Path("~/llama.cpp/build/bin/llama-server").expanduser()
HEALTH_PATHS = ("/health", "/v1/models")
PREFERRED_ALIAS = "MiniCPM5-15b"
# Keep in sync with summarize_me_this_text.llama_server_manager
N_CTX_LADDER = (32768, 24576, 16384, 12288, 8192)
DEFAULT_N_CTX = N_CTX_LADDER[0]
DEFAULT_THREADS = 16
# ~80% utilization per busy worker core (CPUQuota = percent * threads).
# Leave 16 cores free via taskset (UPI headroom). Keep in sync with rezm.
CPU_CAP_PERCENT = 80
CPU_EXCLUDE_CORES = 16
OOM_MARKERS = (
    "out of memory",
    "insufficient memory",
    "failed to allocate",
    "cuda malloc",
    "cuda error",
    "ggml_gallocr_alloc_graph",
    "failed to load model",
    "unable to allocate",
    "oom",
)


class LlamaServerError(RuntimeError):
    """Server missing, refused to start, or never became healthy."""


def host_cpu_count() -> int:
    """Online logical CPUs (ignore this process's affinity)."""
    try:
        out = subprocess.check_output(["nproc", "--all"], text=True, timeout=2)
        n = int(out.strip())
        if n > 0:
            return n
    except (FileNotFoundError, subprocess.SubprocessError, ValueError, OSError):
        pass
    return os.cpu_count() or 1


def cpu_affinity_spec(
    *,
    exclude: int = CPU_EXCLUDE_CORES,
) -> tuple[str, int, int]:
    """
    Return (taskset -c spec, allowed_cpus, host_cpus).

    Leave `exclude` cores free for UPI headroom. Contiguous low range
    so NUMA node0 stays preferred when possible.
    """
    host = host_cpu_count()
    allowed = max(1, min(host, host - max(0, exclude)))
    if allowed <= 1:
        return "0", 1, host
    return f"0-{allowed - 1}", allowed, host


def cpu_quota_percent(
    *,
    percent: int = CPU_CAP_PERCENT,
    threads: int = DEFAULT_THREADS,
) -> int:
    """
    systemd CPUQuota= as percent of *one* CPU.

    Target ~`percent` utilization on each busy worker core:
    with `-t 16` and 80% → 1280 (not 80% of the whole host).
    """
    return max(1, percent * max(1, threads))


def scope_unit_for_port(port: int) -> str:
    return f"summarizers-llama-{port}.scope"


def base_url_for_port(port: int) -> str:
    return f"http://127.0.0.1:{port}/v1"


def is_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.5) -> bool:
    """True if something accepts TCP connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def is_healthy(port: int, timeout: float = 2.0) -> bool:
    for path in HEALTH_PATHS:
        try:
            r = requests.get(f"http://127.0.0.1:{port}{path}", timeout=timeout)
            if r.status_code == 200:
                return True
        except requests.RequestException:
            continue
    return False


def find_healthy_port(ports: tuple[int, ...] = DEFAULT_PORTS) -> int | None:
    for port in ports:
        if is_healthy(port):
            return port
    return None


def find_occupied_port(ports: tuple[int, ...] = DEFAULT_PORTS) -> int | None:
    """First port that is listening (healthy or still loading)."""
    for port in ports:
        if is_port_open(port):
            return port
    return None


class LlamaServerSession:
    """
    Prefer an already-running llama-server (8000 then 8080).
    If a port is open but not healthy yet, wait — never start a second copy.
    Only start a new process if no candidate port is occupied.
    Never stop a server we did not start.
    """

    def __init__(
        self,
        ports: tuple[int, ...] = DEFAULT_PORTS,
        start_port: int = 8000,
        model_path: Path | None = None,
        binary_path: Path | None = None,
        startup_timeout: float = 180.0,
        n_ctx_ladder: tuple[int, ...] | None = None,
    ) -> None:
        self.ports = ports
        self.start_port = start_port
        self.model_path = model_path or DEFAULT_MODEL
        self.binary_path = binary_path or DEFAULT_BINARY
        self.startup_timeout = startup_timeout
        self.n_ctx_ladder = n_ctx_ladder or N_CTX_LADDER
        self.port: int | None = None
        self.n_ctx: int | None = None
        self._process: subprocess.Popen[str] | None = None
        self._scope_unit: str | None = None
        self._started_by_us = False
        self.vram_guard = VramGuard()
        self._log_path = Path("/tmp/rezmyt-llama-server.log")

    @property
    def base_url(self) -> str:
        if self.port is None:
            raise LlamaServerError("Server session not opened")
        return base_url_for_port(self.port)

    def open(self) -> int:
        existing = find_healthy_port(self.ports)
        if existing is not None:
            if self.vram_guard.accept_existing_server(
                existing,
                model_path=self.model_path,
                preferred_alias=PREFERRED_ALIAS,
            ):
                self.port = existing
                self.n_ctx = self._probe_n_ctx(existing)
                print(f"✅ llama-server already healthy on port {existing}")
                if self.n_ctx:
                    print(f"   n_ctx : {self.n_ctx} (existing server)")
                return existing
            print("   Replacing unsuitable llama-server…")
            self.vram_guard.stop_llama_on_ports(self.ports)

        occupied = find_occupied_port(self.ports)
        if occupied is not None:
            print(
                f"⏳ llama-server already listening on port {occupied} "
                "(not healthy yet) — waiting instead of starting another"
            )
            self._wait_until_healthy(occupied, owned=False)
            if self.vram_guard.accept_existing_server(
                occupied,
                model_path=self.model_path,
                preferred_alias=PREFERRED_ALIAS,
            ):
                self.port = occupied
                self._started_by_us = False
                self.n_ctx = self._probe_n_ctx(occupied)
                return occupied
            print("   Replacing unsuitable llama-server…")
            self.vram_guard.stop_llama_on_ports(self.ports)

        # Estimate is advisory only — try n_ctx ladder until one size loads.
        last_err: LlamaServerError | None = None
        print(
            f"📐 n_ctx ladder: {' → '.join(str(c) for c in self.n_ctx_ladder)}"
        )
        for n_ctx in self.n_ctx_ladder:
            self.vram_guard.ensure_for_start(
                self.model_path,
                ctx=n_ctx,
                preferred_alias=PREFERRED_ALIAS,
            )
            try:
                self._start_new(n_ctx=n_ctx)
                self.port = self.start_port
                self.n_ctx = n_ctx
                print(f"   ✅ Loaded with n_ctx={n_ctx}")
                self.vram_guard.restart_pepper_after_load()
                return self.port
            except LlamaServerError as e:
                last_err = e
                print(f"   ⚠️  n_ctx={n_ctx} failed — trying smaller window…")
                print(f"      {e}")
                self._kill_owned_process()

        fallback = find_healthy_port(self.ports) or find_occupied_port(self.ports)
        if fallback is None:
            raise last_err or LlamaServerError(
                "llama-server failed to start at every n_ctx"
            )
        print(f"⚠️  Local start failed; reusing server on port {fallback} instead")
        if not is_healthy(fallback):
            self._wait_until_healthy(fallback, owned=False)
        self.port = fallback
        self._started_by_us = False
        self.n_ctx = self._probe_n_ctx(fallback)
        self.vram_guard.restart_pepper_after_load()
        return fallback

    def close(self) -> None:
        if not self._started_by_us:
            return
        print("\n🛑 Stopping llama-server...")
        self._stop_owned_server()
        self._started_by_us = False
        print("✅ Server stopped.")

    def offer_restart_suspended(self) -> None:
        """After summaries + follow-up Q&A — restart Pepper-X / other AI apps."""
        self.vram_guard.offer_restart()

    def _start_new(self, *, n_ctx: int) -> None:
        if not self.binary_path.is_file():
            raise LlamaServerError(f"llama-server binary not found: {self.binary_path}")
        if not self.model_path.is_file():
            raise LlamaServerError(f"Model not found: {self.model_path}")

        if is_port_open(self.start_port):
            self._wait_until_healthy(self.start_port, owned=False)
            return

        affinity, allowed_cpus, host_cpus = cpu_affinity_spec()
        quota = cpu_quota_percent(threads=DEFAULT_THREADS)
        unit = scope_unit_for_port(self.start_port)
        subprocess.run(
            ["systemctl", "--user", "stop", unit],
            check=False,
            capture_output=True,
            timeout=10,
        )

        print(f"🚀 Starting llama-server on port {self.start_port}...")
        print(f"   Model : {self.model_path.name}")
        print(f"   n_ctx : {n_ctx}  threads: {DEFAULT_THREADS}")
        print(
            f"   CPU   : ~{CPU_CAP_PERCENT}% per worker core "
            f"(CPUQuota={quota}% = {CPU_CAP_PERCENT}×{DEFAULT_THREADS}) "
            f"+ affinity {affinity} "
            f"({allowed_cpus}/{host_cpus}, exclude {CPU_EXCLUDE_CORES})"
        )
        print(f"   Log   : {self._log_path}")

        cmd = [
            "systemd-run",
            "--user",
            f"--unit={unit.removesuffix('.scope')}",
            "--scope",
            "--collect",
            "-p",
            f"CPUQuota={quota}%",
            "--",
            "taskset",
            "-c",
            affinity,
            str(self.binary_path),
            "-m",
            str(self.model_path),
            "--alias",
            "MiniCPM5-15b",
            "--host",
            "127.0.0.1",
            "--port",
            str(self.start_port),
            "-c",
            str(n_ctx),
            "--cache-type-k",
            "q8_0",
            "--cache-type-v",
            "q8_0",
            "-t",
            str(DEFAULT_THREADS),
            "-fa",
            "on",
            "-lm",
            "mlock",
            "-np",
            "1",
            "--reasoning",
            "off",
            "--no-reasoning-preserve",
        ]

        log_file = self._log_path.open("w", encoding="utf-8")
        try:
            self._process = subprocess.Popen(
                cmd,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self._scope_unit = unit
        finally:
            log_file.close()

        self._started_by_us = True
        self._wait_until_healthy(self.start_port, owned=True)

    def _kill_owned_process(self) -> None:
        """Stop a failed owned llama-server so the next n_ctx attempt can bind."""
        self._stop_owned_server()
        self._started_by_us = False
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if not is_port_open(self.start_port):
                return
            time.sleep(0.4)

    def _stop_owned_server(self) -> None:
        """Stop systemd scope (CPUQuota) and/or the owned Popen wrapper."""
        unit = self._scope_unit
        self._scope_unit = None
        if unit:
            try:
                subprocess.run(
                    ["systemctl", "--user", "stop", unit],
                    check=False,
                    capture_output=True,
                    timeout=20,
                )
            except (FileNotFoundError, subprocess.SubprocessError, OSError):
                pass
        proc = self._process
        self._process = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    os.kill(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    return
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                        proc.wait(timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
        except OSError:
            pass

    @staticmethod
    def _probe_n_ctx(port: int) -> int | None:
        try:
            r = requests.get(f"http://127.0.0.1:{port}/v1/models", timeout=5)
            r.raise_for_status()
            data = r.json().get("data") or []
            if not data:
                return None
            meta = data[0].get("meta") or {}
            n_ctx = int(meta.get("n_ctx") or 0)
            return n_ctx if n_ctx > 0 else None
        except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
            return None

    def _log_suggests_oom(self) -> str | None:
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            return None
        for marker in OOM_MARKERS:
            if marker in text:
                return marker
        return None

    def _wait_until_healthy(self, port: int, *, owned: bool) -> None:
        print(f"   Waiting for health on :{port} (timeout {int(self.startup_timeout)}s)...")
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            oom = self._log_suggests_oom() if owned else None
            if oom:
                raise LlamaServerError(
                    f"llama-server reported insufficient VRAM/resources "
                    f"(log marker: {oom!r}).\n{self._read_log_tail()}"
                )
            if owned and self._process is not None and self._process.poll() is not None:
                oom = self._log_suggests_oom()
                detail = (
                    f" Likely VRAM/allocator failure (marker: {oom!r})."
                    if oom
                    else ""
                )
                raise LlamaServerError(
                    f"llama-server exited early (code {self._process.returncode})."
                    f"{detail}\n{self._read_log_tail()}"
                )
            if is_healthy(port):
                print(f"   ✅ Server ready on port {port}")
                return
            if not owned and not is_port_open(port):
                raise LlamaServerError(
                    f"llama-server on port {port} closed before becoming healthy"
                )
            time.sleep(1.5)

        extra = self._read_log_tail() if owned else ""
        oom = self._log_suggests_oom() if owned else None
        hint = f" Possible VRAM issue (marker: {oom!r})." if oom else ""
        raise LlamaServerError(
            f"llama-server did not become healthy on port {port} "
            f"within {int(self.startup_timeout)}s.{hint}\n{extra}"
        )

    def _read_log_tail(self, lines: int = 40) -> str:
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "(no server log)"
        chunk = "\n".join(text.splitlines()[-lines:])
        return f"--- last log lines ({self._log_path}) ---\n{chunk}"
