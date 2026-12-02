"""
edge_spool.py
─────────────────────────────────────────────────────────────────────────────
Disk-Backed Store-and-Forward Offline Telemetry Spooler for Edge Gateways.

Ensures zero telemetry loss during intermittent cellular/satellite backhaul
outages on Raspberry Pi / NVIDIA Jetson field nodes:
- Atomic write-then-rename spooling under OFFLINE_SPOOL_DIR
- Bounded FIFO ring-buffer retention (max_files) to prevent SD/eMMC exhaustion
- Ordered replay on broker reconnection with per-frame acknowledgement deletion
─────────────────────────────────────────────────────────────────────────────
"""

import json
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("EdgeSpooler")


class OfflineTelemetrySpooler:
    """Thread-safe FIFO disk spooler for store-and-forward MQTT/HTTP buffering."""

    def __init__(
        self,
        spool_dir: Optional[str] = None,
        max_files: int = 1000,
    ) -> None:
        resolved_dir = (
            spool_dir if spool_dir is not None else os.environ.get("OFFLINE_SPOOL_DIR", "")
        )
        self.spool_dir = resolved_dir.strip()
        self.max_files = max(1, max_files)
        self._seq = 0
        self._lock = threading.Lock()

        if self.enabled:
            os.makedirs(self.spool_dir, exist_ok=True)

    @property
    def enabled(self) -> bool:
        return bool(self.spool_dir)

    def _list_spooled_files(self) -> List[str]:
        if not self.enabled or not os.path.isdir(self.spool_dir):
            return []
        files = [
            f
            for f in os.listdir(self.spool_dir)
            if f.endswith(".json") and not f.endswith(".tmp.json")
        ]
        files.sort()
        return [os.path.join(self.spool_dir, f) for f in files]

    def pending_count(self) -> int:
        """Return number of spooled frames awaiting uplink delivery."""
        with self._lock:
            return len(self._list_spooled_files())

    def enqueue(self, topic: str, payload: Dict[str, Any]) -> Optional[str]:
        """Persist a telemetry frame to the offline spool directory."""
        if not self.enabled:
            return None

        with self._lock:
            self._seq += 1
            ts_ms = int(time.time() * 1000)
            filename = f"{ts_ms:013d}_{self._seq:06d}.json"
            final_path = os.path.join(self.spool_dir, filename)
            tmp_path = os.path.join(self.spool_dir, f".{filename}.tmp")

            envelope = {"topic": topic, "payload": payload, "spooled_at_ms": ts_ms}
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(envelope, fh)
            os.replace(tmp_path, final_path)

            existing = self._list_spooled_files()
            while len(existing) > self.max_files:
                oldest = existing.pop(0)
                try:
                    os.remove(oldest)
                except OSError:
                    pass
            return final_path

    def flush(self, publish_fn: Callable[[str, Dict[str, Any]], bool], limit: int = 200) -> int:
        """
        Replay up to `limit` spooled frames in FIFO order via `publish_fn(topic, payload)`.
        Stops on first delivery failure so ordering is preserved. Returns flushed count.
        """
        if not self.enabled:
            return 0

        flushed = 0
        with self._lock:
            files = self._list_spooled_files()[:limit]
            for path in files:
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        envelope = json.load(fh)
                    topic = str(envelope["topic"])
                    payload = dict(envelope["payload"])
                except Exception as exc:
                    logger.warning(f"Removing corrupt spool file '{path}': {exc}")
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                    continue

                if publish_fn(topic, payload):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                    flushed += 1
                else:
                    break
        return flushed
