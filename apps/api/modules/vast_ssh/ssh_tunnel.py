"""Quản lý SSH Port Forwarding tới ComfyUI nội bộ & RAM-Disk Vault (/dev/shm/vault_loras)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Protocol

RAMDISK_VAULT_DIR = "/dev/shm/vault_loras"
COMFY_INTERNAL_HOST = "127.0.0.1"
COMFY_INTERNAL_PORT = 8188


class RamDiskSecurityError(RuntimeError):
    """Chặn tuyệt đối việc ghi LoRA bí mật xuống ổ đĩa vật lý của host Vast.ai P2P."""


class RemoteExecutor(Protocol):
    async def run_command(self, cmd: str) -> str: ...
    async def write_bytes(self, remote_path: str, data: bytes) -> None: ...
    async def close(self) -> None: ...


class VastSSHTunnelManager:
    """Quản lý vòng đời SSH Tunnel, stream LoRA vào RAM-disk và xóa sạch trước khi Stop/Destroy."""

    def __init__(
        self,
        *,
        remote_ramdisk_dir: str = RAMDISK_VAULT_DIR,
        local_tunnel_port: int = 18188,
        idle_timeout_min: int = 15,
    ) -> None:
        if not remote_ramdisk_dir.startswith("/dev/shm/"):
            raise RamDiskSecurityError(
                f"Thư mục Vault LoRA bắt buộc phải nằm trong /dev/shm/ (nhận được '{remote_ramdisk_dir}')."
            )
        self.remote_ramdisk_dir = remote_ramdisk_dir.rstrip("/")
        self.local_tunnel_port = local_tunnel_port
        self.idle_timeout_min = idle_timeout_min
        self.last_active_ts: float = time.monotonic()
        self.loaded_loras: list[str] = []

    def mark_active(self) -> None:
        self.last_active_ts = time.monotonic()

    def is_idle_expired(self, now_ts: float | None = None) -> bool:
        current = now_ts if now_ts is not None else time.monotonic()
        return (current - self.last_active_ts) >= (self.idle_timeout_min * 60)

    def build_ssh_tunnel_args(
        self, ssh_host: str, ssh_port: int, ssh_user: str, private_key_path: Path
    ) -> list[str]:
        """Sinh tham số SSH Port Forwarding an toàn (chỉ bind 127.0.0.1 phía local)."""
        return [
            "ssh",
            "-N",
            "-i",
            str(private_key_path),
            "-p",
            str(ssh_port),
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "ServerAliveCountMax=3",
            "-L",
            f"127.0.0.1:{self.local_tunnel_port}:{COMFY_INTERNAL_HOST}:{COMFY_INTERNAL_PORT}",
            f"{ssh_user}@{ssh_host}",
        ]

    async def verify_tmpfs_ramdisk(self, executor: RemoteExecutor) -> None:
        """Bắt buộc kiểm chứng /dev/shm là tmpfs RAM thật trước khi đẩy bất kỳ byte LoRA nào."""
        out = await executor.run_command("mount | grep -E ' on /dev/shm type tmpfs ' || true")
        if "tmpfs" not in out:
            raise RamDiskSecurityError(
                "Phát hiện /dev/shm trên máy thuê KHÔNG phải tmpfs RAM! Hủy nạp LoRA để bảo vệ IP."
            )

    async def stream_lora_to_ramdisk(
        self,
        executor: RemoteExecutor,
        lora_filename: str,
        decrypted_bytes: bytes,
    ) -> str:
        """Giải mã ở phía Control Plane rồi đẩy thẳng bytes vào RAM-Disk Vault (0 byte lên /data)."""
        safe_name = Path(lora_filename).name
        if not safe_name.endswith(".safetensors"):
            raise ValueError(f"Tên tệp LoRA không hợp lệ: '{lora_filename}'.")
        await self.verify_tmpfs_ramdisk(executor)
        await executor.run_command(
            f"mkdir -p {self.remote_ramdisk_dir} && chmod 700 {self.remote_ramdisk_dir}"
        )
        remote_path = f"{self.remote_ramdisk_dir}/{safe_name}"
        await executor.write_bytes(remote_path, decrypted_bytes)
        if safe_name not in self.loaded_loras:
            self.loaded_loras.append(safe_name)
        self.mark_active()
        return remote_path

    async def wipe_ramdisk(self, executor: RemoteExecutor) -> dict[str, Any]:
        """Xóa trắng toàn bộ LoRA trong RAM-disk trước khi STOP/DESTROY hoặc Auto-Idle Stop."""
        await executor.run_command(
            f"if [ -d {self.remote_ramdisk_dir} ]; then "
            f"(command -v shred >/dev/null 2>&1 && find {self.remote_ramdisk_dir} -type f -exec shred -u -n 1 {{}} + || true); "
            f"rm -rf {self.remote_ramdisk_dir}/*; fi"
        )
        remaining = (
            await executor.run_command(
                f"find {self.remote_ramdisk_dir} -type f 2>/dev/null | wc -l || echo 0"
            )
        ).strip()
        if remaining != "0":
            raise RamDiskSecurityError(
                f"Xóa RAM-Disk chưa sạch! Vẫn còn {remaining} tệp trong {self.remote_ramdisk_dir}."
            )
        self.loaded_loras.clear()
        return {"wiped": True, "remaining_files": 0}

    async def safe_stop_with_wipe(
        self, executor: RemoteExecutor, stop_callback: Any
    ) -> dict[str, Any]:
        """Bắt buộc xóa sạch RAM-Disk Vault TRƯỚC khi gọi lệnh Stop/Destroy của Vast.ai."""
        wipe_res = await self.wipe_ramdisk(executor)
        stop_res = stop_callback()
        return {"wipe": wipe_res, "stop_result": stop_res}
