#!/usr/bin/env python3
"""
Batch VMware vCenter poller for Zabbix trapper templates.

The poller minimizes vCenter REST sessions by collecting a rotating batch of VMs
inside one vAPI session and sending all values to Zabbix with the sender protocol.
It uses only Python standard library modules and is compatible with Python 3.12.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import ssl
import struct
import sys
import tempfile
import time
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener, urlopen


LOG = logging.getLogger("vmware_batch_poller")

DEFAULT_FILESYSTEM_INCLUDE_PATH_REGEXES = [
    r"^/$",
    r"^/boot$",
    r"^/boot/efi$",
    r"^[A-Za-z]:[\\/]*$",
]

DEFAULT_FILESYSTEM_EXCLUDE_PATH_PREFIXES = [
    "/var/lib/kubelet",
    "/var/lib/docker",
    "/var/run/docker",
    "/run/docker",
    "/var/lib/containerd",
    "/run/containerd",
    "/var/lib/rancher/k3s/agent/kubelet",
]


class PollerError(Exception):
    pass


class VCenterApiError(PollerError):
    def __init__(self, message: str, status: int = 0, body: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.body = body


@dataclass
class SenderValue:
    host: str
    key: str
    value: Any
    clock: int

    def as_sender_dict(self) -> dict[str, Any]:
        if isinstance(self.value, (dict, list)):
            value = json.dumps(self.value, separators=(",", ":"), ensure_ascii=False)
        elif self.value is None:
            value = ""
        else:
            value = str(self.value)
        return {"host": self.host, "key": self.key, "value": value, "clock": self.clock}


def now_ts() -> int:
    return int(time.time())


def load_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json_file(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def normalize_url(url: str) -> str:
    url = url.rstrip("/")
    if url.endswith("/sdk"):
        url = url[:-4]
    return url


def safe_name(value: str) -> str:
    return " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())


def power_state_num(value: str) -> int:
    return {"POWERED_OFF": 0, "POWERED_ON": 1, "SUSPENDED": 2}.get(str(value or ""), 3)


def hash_string(value: str) -> str:
    h = 0
    for ch in str(value or ""):
        h = ((h << 5) - h) + ord(ch)
        h &= 0xFFFFFFFF
    return format(h, "x")


def filesystem_id(path: str) -> str:
    clean = "".join(ch if ch.isalnum() or ch in "_.-" else "_" for ch in str(path or "fs"))
    clean = clean.strip("_") or "root"
    if len(clean) > 48:
        clean = clean[:48]
    return f"{clean}_{hash_string(path)}"


def normalize_filesystem_path(path: str) -> str:
    normalized = str(path or "").replace("\\", "/")
    if normalized != "/":
        normalized = normalized.rstrip("/")
    return normalized or "/"


def path_has_prefix(path: str, prefix: str) -> bool:
    normalized_path = normalize_filesystem_path(path)
    normalized_prefix = normalize_filesystem_path(prefix)
    if normalized_prefix == "/":
        return normalized_path == "/"
    return normalized_path == normalized_prefix or normalized_path.startswith(normalized_prefix + "/")


def list_config_value(value: Any, default: list[str]) -> list[str]:
    if value is None:
        return list(default)
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    raise PollerError("List configuration value must be an array")


def filter_filesystems(filesystems: list[dict[str, Any]], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    include_regexes = list_config_value(cfg.get("filesystem_include_path_regexes"), DEFAULT_FILESYSTEM_INCLUDE_PATH_REGEXES)
    prefixes = list_config_value(cfg.get("filesystem_exclude_path_prefixes"), DEFAULT_FILESYSTEM_EXCLUDE_PATH_PREFIXES)
    exclude_regexes = list_config_value(cfg.get("filesystem_exclude_path_regexes"), [])
    filtered = []
    for fs in filesystems:
        path = str(fs.get("path") or "")
        if include_regexes and not any(re.search(pattern, path) for pattern in include_regexes):
            LOG.debug("Filesystem excluded by include list: %s", path)
            continue
        if any(path_has_prefix(path, prefix) for prefix in prefixes):
            LOG.debug("Filesystem excluded by prefix: %s", path)
            continue
        if any(re.search(pattern, path) for pattern in exclude_regexes):
            LOG.debug("Filesystem excluded by regex: %s", path)
            continue
        filtered.append(fs)
    return filtered


class VCenterClient:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.url = normalize_url(str(cfg["url"]))
        self.username = str(cfg["username"])
        self.password = resolve_secret(cfg)
        self.session_endpoint = str(cfg.get("session_endpoint", "/rest/com/vmware/cis/session"))
        if not self.session_endpoint.startswith("/"):
            self.session_endpoint = "/" + self.session_endpoint
        self.timeout = int(cfg.get("timeout", 60))
        self.proxy = cfg.get("proxy") or None
        self.token = ""
        self.verify_ssl = bool(cfg.get("verify_ssl", True))
        self.ssl_context = None if self.verify_ssl else ssl._create_unverified_context()
        handlers = []
        if self.proxy:
            handlers.append(ProxyHandler({"http": str(self.proxy), "https": str(self.proxy)}))
        if self.ssl_context is not None:
            handlers.append(HTTPSHandler(context=self.ssl_context))
        self.opener = build_opener(*handlers) if handlers else None
        self.session_status = {
            "status": 0,
            "http_code": 0,
            "logout_status": 2,
            "logout_http_code": 0,
            "error": "",
            "logout_error": "",
        }

    def _request(self, method: str, path: str, body: bytes | None = None, auth_basic: bool = False) -> Any:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if auth_basic:
            import base64

            raw = f"{self.username}:{self.password}".encode("utf-8")
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
        elif self.token:
            headers["vmware-api-session-id"] = self.token
            headers["Cookie"] = "vmware-api-session-id=" + self.token

        req = Request(self.url + path, data=body, headers=headers, method=method.upper())
        try:
            open_fn = self.opener.open if self.opener else urlopen
            with open_fn(req, timeout=self.timeout) as resp:
                raw_body = resp.read().decode("utf-8", errors="replace")
                return resp.status, raw_body
        except HTTPError as exc:
            raw_body = exc.read().decode("utf-8", errors="replace")
            return exc.code, raw_body
        except URLError as exc:
            raise VCenterApiError(f"VMware API request failed: {path}. URL error: {exc}") from exc

    @staticmethod
    def parse_response(raw_body: str) -> Any:
        if raw_body == "":
            return raw_body
        try:
            parsed = json.loads(raw_body)
            if isinstance(parsed, dict) and "value" in parsed:
                return parsed["value"]
            return parsed
        except json.JSONDecodeError:
            return raw_body.strip('"')

    def login(self) -> None:
        status, body = self._request("POST", self.session_endpoint, b"", auth_basic=True)
        self.session_status["http_code"] = status
        if status < 200 or status >= 300:
            self.session_status["status"] = 0
            self.session_status["error"] = f"Cannot create VMware API session. HTTP status: {status}. Response: {body}"
            raise VCenterApiError(self.session_status["error"], status, body)
        token = self.parse_response(body)
        if not isinstance(token, str) or not token:
            self.session_status["status"] = 0
            self.session_status["error"] = "VMware API session token is empty or invalid."
            raise VCenterApiError(self.session_status["error"], status, body)
        self.token = token
        self.session_status["status"] = 1

    def logout(self) -> None:
        if not self.token:
            self.session_status["logout_status"] = 2
            return
        try:
            status, body = self._request("DELETE", self.session_endpoint)
            self.session_status["logout_http_code"] = status
            if 200 <= status < 300:
                self.session_status["logout_status"] = 1
            else:
                self.session_status["logout_status"] = 0
                self.session_status["logout_error"] = (
                    f"Cannot close VMware API session. HTTP status: {status}. Response: {body}"
                )
        except Exception as exc:
            self.session_status["logout_status"] = 0
            self.session_status["logout_error"] = str(exc)
        finally:
            self.token = ""

    def get(self, path: str) -> Any:
        status, body = self._request("GET", path)
        if status == 401:
            self.login()
            status, body = self._request("GET", path)
        if status < 200 or status >= 300:
            raise VCenterApiError(f"VMware API request failed: {path}. HTTP status: {status}. Response: {body}", status, body)
        return self.parse_response(body)

    def list_vms(self) -> list[dict[str, Any]]:
        data = self.get("/rest/vcenter/vm")
        return data if isinstance(data, list) else []

    def vm_detail(self, vm_id: str) -> dict[str, Any]:
        data = self.get("/api/vcenter/vm/" + quote(vm_id, safe=""))
        return data if isinstance(data, dict) else {}

    def vm_filesystems(self, vm_id: str) -> Any:
        encoded = quote(vm_id, safe="")
        first_error = None
        try:
            return self.get(f"/api/vcenter/vm/{encoded}/guest/local-filesystem")
        except VCenterApiError as exc:
            first_error = exc
            if exc.status not in (404, 405):
                raise
        try:
            return self.get(f"/rest/vcenter/vm/{encoded}/guest/local-filesystem")
        except VCenterApiError as exc:
            if first_error:
                raise VCenterApiError(f"{first_error}. Fallback /rest error: {exc}", exc.status, exc.body) from exc
            raise


class ZabbixSender:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.server = str(cfg["server"])
        self.port = int(cfg.get("port", 10051))
        self.timeout = int(cfg.get("timeout", 30))
        self.chunk_size = int(cfg.get("chunk_size", 250))

    def send(self, values: list[SenderValue], dry_run: bool = False) -> dict[str, Any]:
        if dry_run:
            return {"dry_run": True, "processed": len(values), "failed": 0, "total": len(values)}
        total_processed = 0
        total_failed = 0
        responses = []
        for start in range(0, len(values), self.chunk_size):
            chunk = values[start : start + self.chunk_size]
            response = self._send_chunk(chunk)
            responses.append(response)
            info = str(response.get("info", ""))
            parsed = parse_sender_info(info)
            total_processed += parsed.get("processed", 0)
            total_failed += parsed.get("failed", 0)
        return {"processed": total_processed, "failed": total_failed, "total": len(values), "responses": responses}

    def _send_chunk(self, values: list[SenderValue]) -> dict[str, Any]:
        body = json.dumps(
            {"request": "sender data", "data": [value.as_sender_dict() for value in values]},
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        packet = b"ZBXD\x01" + struct.pack("<Q", len(body)) + body
        with socket.create_connection((self.server, self.port), timeout=self.timeout) as sock:
            sock.sendall(packet)
            header = recv_exact(sock, 13)
            if not header.startswith(b"ZBXD\x01"):
                raise PollerError("Invalid Zabbix sender response header")
            length = struct.unpack("<Q", header[5:13])[0]
            payload = recv_exact(sock, length)
        return json.loads(payload.decode("utf-8"))


def recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise PollerError("Unexpected EOF from Zabbix sender socket")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def parse_sender_info(info: str) -> dict[str, int]:
    result = {"processed": 0, "failed": 0, "total": 0}
    for key, value in re.findall(r"(processed|failed|total):\s*(\d+)", info):
        result[key] = int(value)
    return result


def resolve_secret(cfg: dict[str, Any]) -> str:
    if "password" in cfg:
        return str(cfg["password"])
    env_name = cfg.get("password_env")
    if env_name and os.environ.get(str(env_name)):
        return os.environ[str(env_name)]
    raise PollerError("vCenter password is not set. Use password or password_env.")


def vm_host_name(vcenter_cfg: dict[str, Any], vm_id: str, vm_name: str) -> str:
    fmt = str(vcenter_cfg.get("vm_host_format", "VM_{vm_id}"))
    safe_vcenter = str(vcenter_cfg.get("name", "vcenter")).replace(" ", "_")
    return fmt.format(vcenter=safe_vcenter, vm_id=vm_id, vm_name=vm_name)


def inventory_row(vcenter_cfg: dict[str, Any], vm: dict[str, Any], ts: int) -> dict[str, Any]:
    vm_id = str(vm.get("vm") or "")
    name = safe_name(str(vm.get("name") or vm_id))
    return {
        "vm": vm_id,
        "name": name,
        "host": vm_host_name(vcenter_cfg, vm_id, name),
        "visible_name": str(vcenter_cfg.get("vm_visible_name_format", "[VM] {vm_name}")).format(
            vm_id=vm_id, vm_name=name, vcenter=vcenter_cfg.get("name", "vcenter")
        ),
        "power_state": str(vm.get("power_state") or "UNKNOWN"),
        "cpu_count": vm.get("cpu_count"),
        "memory_size_MiB": vm.get("memory_size_MiB"),
        "last_seen": ts,
    }


def build_vm_discovery(vcenter_cfg: dict[str, Any], inventory: dict[str, dict[str, Any]]) -> dict[str, Any]:
    data = []
    for row in sorted(inventory.values(), key=lambda item: item["vm"]):
        if row.get("power_state") != "POWERED_ON":
            continue
        data.append(
            {
                "{#VM.ID}": row["vm"],
                "{#VM.NAME}": row["name"],
                "{#VM.HOST}": row["host"],
                "{#VM.VISIBLE_NAME}": row["visible_name"],
                "{#VM.POWER_STATE}": row["power_state"],
                "{#VCENTER.NAME}": str(vcenter_cfg.get("name", "vcenter")),
            }
        )
    return {"data": data}


def extract_disks(detail: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    disks = []
    total = 0
    raw_disks = detail.get("disks") if isinstance(detail, dict) else None
    if not isinstance(raw_disks, dict):
        return disks, total
    for key, disk in raw_disks.items():
        if not isinstance(disk, dict):
            disk = {}
        cap = int(disk.get("capacity") or 0)
        total += cap
        backing = disk.get("backing") if isinstance(disk.get("backing"), dict) else {}
        scsi = disk.get("scsi") if isinstance(disk.get("scsi"), dict) else {}
        disks.append(
            {
                "key": str(key),
                "label": disk.get("label") or "",
                "type": disk.get("type") or "",
                "capacity": cap,
                "capacity_GB": round(cap / 1073741824, 2) if cap else 0,
                "backing_type": backing.get("type") or "",
                "vmdk_file": backing.get("vmdk_file") or "",
                "scsi_bus": scsi.get("bus"),
                "scsi_unit": scsi.get("unit"),
            }
        )
    return disks, total


def extract_filesystems(data: Any) -> list[dict[str, Any]]:
    filesystems = []
    if isinstance(data, list):
        iterator = []
        for idx, row in enumerate(data):
            if isinstance(row, dict) and isinstance(row.get("value"), dict):
                iterator.append((str(row.get("key") or idx), row["value"]))
            elif isinstance(row, dict):
                iterator.append((str(row.get("path") or row.get("mount_point") or row.get("name") or idx), row))
    elif isinstance(data, dict):
        value = data.get("value")
        if isinstance(value, list):
            iterator = []
            for idx, row in enumerate(value):
                if isinstance(row, dict) and isinstance(row.get("value"), dict):
                    iterator.append((str(row.get("key") or idx), row["value"]))
                elif isinstance(row, dict):
                    iterator.append((str(row.get("path") or row.get("mount_point") or row.get("name") or idx), row))
        elif isinstance(value, dict):
            iterator = list(value.items())
        else:
            iterator = list(data.items())
    else:
        iterator = []
    for path, info in iterator:
        if not isinstance(info, dict):
            continue
        capacity = int(info.get("capacity") or 0)
        free = int(info.get("free_space") or info.get("freeSpace") or 0)
        if capacity <= 0:
            continue
        used = max(capacity - free, 0)
        mappings = info.get("mappings") if isinstance(info.get("mappings"), list) else []
        virtual_disks = []
        for mapping in mappings:
            if isinstance(mapping, dict) and mapping.get("disk") is not None:
                virtual_disks.append(str(mapping["disk"]))
        filesystems.append(
            {
                "fs_id": filesystem_id(path),
                "path": str(path),
                "filesystem": str(info.get("filesystem") or ""),
                "capacity": capacity,
                "free_space": free,
                "used_space": used,
                "pfree": round((free / capacity) * 100, 2),
                "pused": round((used / capacity) * 100, 2),
                "virtual_disks": ", ".join(virtual_disks),
            }
        )
    return filesystems


def select_batch(powered_on: list[dict[str, Any]], cursor: int, batch_size: int) -> tuple[list[dict[str, Any]], int]:
    if not powered_on:
        return [], 0
    batch_size = max(1, batch_size)
    cursor = cursor % len(powered_on)
    batch = []
    idx = cursor
    while len(batch) < min(batch_size, len(powered_on)):
        batch.append(powered_on[idx])
        idx = (idx + 1) % len(powered_on)
    return batch, idx


def append_vcenter_values(values: list[SenderValue], host: str, session: dict[str, Any], stats: dict[str, Any], ts: int) -> None:
    values.extend(
        [
            SenderValue(host, "vmware.batch.session.status", session.get("status", 0), ts),
            SenderValue(host, "vmware.batch.session.http_code", session.get("http_code", 0), ts),
            SenderValue(host, "vmware.batch.session.logout.status", session.get("logout_status", 2), ts),
            SenderValue(host, "vmware.batch.session.logout.http_code", session.get("logout_http_code", 0), ts),
            SenderValue(host, "vmware.batch.session.error", session.get("error", ""), ts),
            SenderValue(host, "vmware.batch.session.logout.error", session.get("logout_error", ""), ts),
            SenderValue(host, "vmware.batch.vm.total", stats.get("vm_total", 0), ts),
            SenderValue(host, "vmware.batch.vm.powered_on", stats.get("vm_powered_on", 0), ts),
            SenderValue(host, "vmware.batch.failed.vm.count", stats.get("failed_vm_count", 0), ts),
            SenderValue(host, "vmware.batch.last.run", ts, ts),
            SenderValue(host, "vmware.batch.cursor", stats.get("cursor", 0), ts),
            SenderValue(host, "vmware.batch.size", stats.get("batch_size", 0), ts),
        ]
    )


def append_vm_values(
    values: list[SenderValue],
    host: str,
    row: dict[str, Any],
    detail: dict[str, Any],
    filesystems: list[dict[str, Any]],
    ts: int,
    fs_error: str = "",
    metric_filesystems: list[dict[str, Any]] | None = None,
) -> None:
    disks, disk_total = extract_disks(detail)
    filesystem_values = filesystems if metric_filesystems is None else metric_filesystems
    values.extend(
        [
            SenderValue(host, "vmware.batch.vm.poll.status", 1, ts),
            SenderValue(host, "vmware.batch.vm.poll.error", "", ts),
            SenderValue(host, "vmware.batch.vm.poll.last_success", ts, ts),
            SenderValue(host, "vmware.batch.vm.name", row.get("name", ""), ts),
            SenderValue(host, "vmware.batch.vm.power_state", power_state_num(str(row.get("power_state"))), ts),
            SenderValue(host, "vmware.batch.vm.cpu_count", row.get("cpu_count") or 0, ts),
            SenderValue(host, "vmware.batch.vm.memory.size", int(row.get("memory_size_MiB") or 0) * 1048576, ts),
            SenderValue(host, "vmware.batch.vm.guest_os", detail.get("guest_OS") or "", ts),
            SenderValue(host, "vmware.batch.vm.hardware.version", (detail.get("hardware") or {}).get("version") or "", ts),
            SenderValue(host, "vmware.batch.vm.disk.count", len(disks), ts),
            SenderValue(host, "vmware.batch.vm.disk.capacity.total", disk_total, ts),
            SenderValue(host, "vmware.batch.vm.disks.json", disks, ts),
            SenderValue(host, "vmware.batch.vm.vmdk.files", "\n".join(
                f"{d['label']}: {d['vmdk_file']} ({d['capacity_GB']} GB)" for d in disks if d.get("vmdk_file")
            ), ts),
            SenderValue(host, "vmware.batch.vm.fs.count", len(filesystems), ts),
            SenderValue(host, "vmware.batch.vm.fs.error", fs_error, ts),
            SenderValue(host, "vmware.batch.vm.fs.discovery", {
                "data": [
                    {"{#FS.ID}": fs["fs_id"], "{#FS.PATH}": fs["path"], "{#FS.TYPE}": fs["filesystem"]}
                    for fs in filesystems
                ]
            }, ts),
        ]
    )
    for fs in filesystem_values:
        fs_id = fs["fs_id"]
        values.extend(
            [
                SenderValue(host, f"vmware.batch.vm.fs.capacity[{fs_id}]", fs["capacity"], ts),
                SenderValue(host, f"vmware.batch.vm.fs.free[{fs_id}]", fs["free_space"], ts),
                SenderValue(host, f"vmware.batch.vm.fs.used[{fs_id}]", fs["used_space"], ts),
                SenderValue(host, f"vmware.batch.vm.fs.pfree[{fs_id}]", fs["pfree"], ts),
                SenderValue(host, f"vmware.batch.vm.fs.pused[{fs_id}]", fs["pused"], ts),
                SenderValue(host, f"vmware.batch.vm.fs.type[{fs_id}]", fs["filesystem"], ts),
                SenderValue(host, f"vmware.batch.vm.fs.virtual_disks[{fs_id}]", fs["virtual_disks"], ts),
            ]
        )


def append_vm_failure(values: list[SenderValue], host: str, error: str, ts: int) -> None:
    values.extend(
        [
            SenderValue(host, "vmware.batch.vm.poll.status", 0, ts),
            SenderValue(host, "vmware.batch.vm.poll.error", error, ts),
        ]
    )


def run_vcenter(config: dict[str, Any], vcenter_cfg: dict[str, Any], dry_run: bool = False) -> int:
    ts = now_ts()
    name = str(vcenter_cfg["name"])
    state_dir = Path(str(vcenter_cfg.get("state_dir") or Path(config.get("state_dir", "state")) / name))
    state_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_dir / "state.json"
    inventory_path = state_dir / "inventory.json"
    failures_path = state_dir / "failures.json"
    payload_path = state_dir / "last_payload.json"

    state = load_json_file(state_path, {"cursor": 0})
    inventory = load_json_file(inventory_path, {})
    failures = load_json_file(failures_path, {})
    known_filesystems = state.get("known_filesystems", {})
    if not isinstance(known_filesystems, dict):
        known_filesystems = {}
    values: list[SenderValue] = []
    stats = {
        "vm_total": len(inventory),
        "vm_powered_on": sum(1 for row in inventory.values() if row.get("power_state") == "POWERED_ON"),
        "failed_vm_count": 0,
        "cursor": state.get("cursor", 0),
        "batch_size": int(vcenter_cfg.get("batch_size", 100)),
    }
    vcenter_host = str(vcenter_cfg["zabbix_host"])
    inventory_interval = int(vcenter_cfg.get("inventory_interval_seconds", 1800))
    update_inventory = ts - int(state.get("inventory_updated_at", 0)) >= inventory_interval or not inventory
    first_inventory = not inventory
    send_new_filesystem_values = bool(vcenter_cfg.get("send_new_filesystem_values_immediately", False))
    client = VCenterClient(vcenter_cfg)

    try:
        client.login()
        if update_inventory:
            LOG.info("Updating inventory for %s", name)
            listed = client.list_vms()
            new_inventory: dict[str, dict[str, Any]] = {}
            for vm in listed:
                row = inventory_row(vcenter_cfg, vm, ts)
                if not row["vm"]:
                    continue
                old = inventory.get(row["vm"], {})
                if old.get("last_powered_on"):
                    row["last_powered_on"] = old["last_powered_on"]
                if row["power_state"] == "POWERED_ON":
                    row["last_powered_on"] = ts
                new_inventory[row["vm"]] = row
            inventory = new_inventory
            state["inventory_updated_at"] = ts

        powered_on = sorted([row for row in inventory.values() if row.get("power_state") == "POWERED_ON"], key=lambda row: row["vm"])
        skip_first_batch = bool(vcenter_cfg.get("skip_batch_on_first_inventory", True)) and first_inventory
        if skip_first_batch:
            LOG.info("First inventory for %s was sent; skipping VM metric batch until discovered hosts are created", name)
            batch, next_cursor = [], int(state.get("cursor", 0))
            state["host_discovery_sent_at"] = ts
        else:
            batch, next_cursor = select_batch(powered_on, int(state.get("cursor", 0)), int(vcenter_cfg.get("batch_size", 100)))
            state["cursor"] = next_cursor
        stats.update({"vm_total": len(inventory), "vm_powered_on": len(powered_on), "cursor": next_cursor, "batch_size": len(batch)})
        values.append(SenderValue(vcenter_host, "vmware.batch.vm.discovery", build_vm_discovery(vcenter_cfg, inventory), ts))

        for row in batch:
            host = row["host"]
            try:
                detail = client.vm_detail(row["vm"]) if bool(vcenter_cfg.get("collect_details", True)) else {}
            except Exception as exc:
                error = str(exc)
                LOG.warning("VM poll failed for %s (%s): %s", row["name"], row["vm"], error)
                old = failures.get(row["vm"], {})
                failures[row["vm"]] = {
                    "host": host,
                    "name": row["name"],
                    "failed_part": "vm_detail",
                    "last_error": error,
                    "last_error_time": ts,
                    "consecutive_failures": int(old.get("consecutive_failures", 0)) + 1,
                }
                append_vm_failure(values, host, error, ts)
                continue

            filesystems: list[dict[str, Any]] = []
            fs_error = ""
            fs_collection_enabled = bool(vcenter_cfg.get("collect_filesystems", True))
            if fs_collection_enabled:
                try:
                    fs_raw = client.vm_filesystems(row["vm"])
                    filesystems = filter_filesystems(extract_filesystems(fs_raw), vcenter_cfg)
                except Exception as exc:
                    fs_error = str(exc)
                    LOG.warning("VM filesystem poll failed for %s (%s): %s", row["name"], row["vm"], fs_error)

            previous_fs_ids_raw = known_filesystems.get(row["vm"], [])
            previous_fs_ids = set(str(fs_id) for fs_id in previous_fs_ids_raw) if isinstance(previous_fs_ids_raw, list) else set()
            if send_new_filesystem_values:
                metric_filesystems = filesystems
            else:
                metric_filesystems = [fs for fs in filesystems if fs["fs_id"] in previous_fs_ids]
            append_vm_values(values, host, row, detail, filesystems, ts, fs_error=fs_error, metric_filesystems=metric_filesystems)

            if fs_error:
                old = failures.get(row["vm"], {})
                failures[row["vm"]] = {
                    "host": host,
                    "name": row["name"],
                    "failed_part": "guest_filesystems",
                    "last_error": fs_error,
                    "last_error_time": ts,
                    "consecutive_failures": int(old.get("consecutive_failures", 0)) + 1,
                }
            else:
                failures.pop(row["vm"], None)
                if fs_collection_enabled:
                    known_filesystems[row["vm"]] = [fs["fs_id"] for fs in filesystems]
    except Exception as exc:
        LOG.error("vCenter poll failed for %s: %s", name, exc)
        client.session_status["error"] = str(exc)
    finally:
        client.logout()

    stats["failed_vm_count"] = len(failures)
    append_vcenter_values(values, vcenter_host, client.session_status, stats, ts)

    sender_result = {"dry_run": True, "processed": 0, "failed": 0, "total": len(values)}
    if values:
        if not dry_run:
            write_json_file(payload_path, [value.as_sender_dict() for value in values])
        sender = ZabbixSender(config["zabbix_sender"])
        sender_result = sender.send(values, dry_run=dry_run)
    if not dry_run:
        state["last_run"] = ts
        state["last_session"] = client.session_status
        state["last_sender"] = sender_result
        state["known_filesystems"] = known_filesystems
        write_json_file(state_path, state)
        write_json_file(inventory_path, inventory)
        write_json_file(failures_path, failures)
    else:
        LOG.info("Dry run: state, inventory, failures and payload files were not changed")
    LOG.info("Sent %s values for %s: %s", len(values), name, sender_result)
    sender_failed = int(sender_result.get("failed", 0))
    sender_processed = int(sender_result.get("processed", 0))
    if sender_failed:
        LOG.warning("Zabbix sender rejected %s of %s values for %s", sender_failed, sender_result.get("total", len(values)), name)
    if sender_failed and sender_processed == 0:
        return 2
    return 0


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    if "zabbix_sender" not in cfg:
        raise PollerError("Config must contain zabbix_sender section")
    if "vcenters" not in cfg or not cfg["vcenters"]:
        raise PollerError("Config must contain at least one vcenter")
    return cfg


def setup_logging(config: dict[str, Any], debug: bool = False) -> None:
    level = logging.DEBUG if debug else logging.INFO
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    log_file = config.get("log_file")
    if log_file:
        Path(str(log_file)).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(str(log_file), encoding="utf-8"))
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Batch VMware vCenter poller for Zabbix")
    parser.add_argument("-c", "--config", required=True, help="Path to JSON config")
    parser.add_argument("--vcenter", help="Only run one vCenter by name")
    parser.add_argument("--dry-run", action="store_true", help="Collect and build payload, but do not send to Zabbix")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    args = parser.parse_args(argv)

    try:
        config = load_config(Path(args.config))
        setup_logging(config, args.debug)
        rc = 0
        for vcenter_cfg in config["vcenters"]:
            if args.vcenter and str(vcenter_cfg.get("name")) != args.vcenter:
                continue
            rc = max(rc, run_vcenter(config, vcenter_cfg, dry_run=args.dry_run))
        return rc
    except Exception as exc:
        logging.basicConfig(level=logging.ERROR, format="%(asctime)s %(levelname)s %(message)s")
        LOG.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
