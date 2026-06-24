#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
https_subnet_discovery.py

External check script for Zabbix LLD.

v2:
- scans CIDR subnets for open TLS/HTTPS ports;
- tries reverse DNS/PTR for each discovered IP;
- if PTR exists, uses it as {#CERT.HOSTNAME} for SNI/hostname validation;
- always keeps IP as {#CERT.IP} for the actual connection address.

Usage:
  https_subnet_discovery.py "192.0.2.0/24,198.51.100.0/24" "443" "1" "64" "1024" "1" "0"

Arguments:
  1. CIDR list, comma-separated
  2. Port list, comma-separated
  3. TCP connect timeout, seconds
  4. Worker threads
  5. Max hosts per network safety limit
  6. Use PTR lookup: 1/0
  7. Verify PTR by forward DNS: 1/0
"""

import sys
import json
import socket
import ipaddress
from concurrent.futures import ThreadPoolExecutor, as_completed


def to_bool(value, default=False):
    if value is None:
        return default

    v = str(value).strip().lower()

    if v in ("1", "true", "yes", "y", "on"):
        return True

    if v in ("0", "false", "no", "n", "off"):
        return False

    return default


def parse_ports(value):
    ports = []
    for part in str(value).split(","):
        part = part.strip()
        if not part:
            continue

        port = int(part)
        if port < 1 or port > 65535:
            raise ValueError("Invalid port: %s" % part)

        ports.append(port)

    if not ports:
        raise ValueError("Port list is empty")

    return ports


def parse_networks(value, max_hosts):
    ips = []

    for part in str(value).split(","):
        part = part.strip()
        if not part:
            continue

        net = ipaddress.ip_network(part, strict=False)
        hosts = list(net.hosts())

        if not hosts and net.num_addresses == 1:
            hosts = [net.network_address]

        if len(hosts) > max_hosts:
            raise RuntimeError(
                "Network %s has %s hosts, limit is %s. Increase {$CERT.SCAN.MAX_HOSTS} if needed."
                % (part, len(hosts), max_hosts)
            )

        for ip in hosts:
            ips.append(str(ip))

    if not ips:
        raise ValueError("CIDR list produced no IP addresses")

    return ips


def is_port_open(ip, port, timeout):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False


def normalize_hostname(hostname):
    hostname = str(hostname or "").strip().rstrip(".")

    if not hostname:
        return ""

    return hostname


def forward_resolves_to_ip(hostname, ip, port):
    try:
        infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
        resolved_ips = set()

        for info in infos:
            sockaddr = info[4]
            if sockaddr:
                resolved_ips.add(sockaddr[0])

        return ip in resolved_ips
    except Exception:
        return False


def resolve_hostname_for_ip(ip, port, use_ptr, verify_ptr):
    """
    Return tuple: (hostname_for_sni, ptr_hostname, resolved_by_ptr)
    """
    if not use_ptr:
        return ip, "", "no"

    try:
        ptr_hostname = normalize_hostname(socket.gethostbyaddr(ip)[0])
    except Exception:
        return ip, "", "no"

    if not ptr_hostname:
        return ip, "", "no"

    if verify_ptr and not forward_resolves_to_ip(ptr_hostname, ip, port):
        return ip, ptr_hostname, "no"

    return ptr_hostname, ptr_hostname, "yes"


def make_id(ip, port):
    value = "%s_%s" % (ip, port)
    result = []

    for ch in value:
        if ch.isalnum() or ch in ("_", ".", "-"):
            result.append(ch)
        else:
            result.append("_")

    return "".join(result).replace(".", "_")


def main():
    cidrs = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1/32"
    ports_arg = sys.argv[2] if len(sys.argv) > 2 else "443"
    timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 64
    max_hosts = int(sys.argv[5]) if len(sys.argv) > 5 else 1024
    use_ptr = to_bool(sys.argv[6], True) if len(sys.argv) > 6 else True
    verify_ptr = to_bool(sys.argv[7], False) if len(sys.argv) > 7 else False

    if timeout <= 0:
        timeout = 1.0

    if workers < 1:
        workers = 1

    if max_hosts < 1:
        max_hosts = 1

    ports = parse_ports(ports_arg)
    ips = parse_networks(cidrs, max_hosts)

    discovered = []
    future_map = {}

    with ThreadPoolExecutor(max_workers=workers) as executor:
        for ip in ips:
            for port in ports:
                future = executor.submit(is_port_open, ip, port, timeout)
                future_map[future] = (ip, port)

        for future in as_completed(future_map):
            ip, port = future_map[future]

            try:
                opened = future.result()
            except Exception:
                opened = False

            if opened:
                discovered.append((ip, port))

    data = []

    # Resolve PTR only for open ports, not for the whole subnet.
    for ip, port in sorted(discovered, key=lambda x: (x[0], x[1])):
        hostname, ptr_hostname, resolved_by_ptr = resolve_hostname_for_ip(
            ip=ip,
            port=port,
            use_ptr=use_ptr,
            verify_ptr=verify_ptr,
        )

        if resolved_by_ptr == "yes":
            visible_name = "%s (%s:%s)" % (hostname, ip, port)
        else:
            visible_name = "%s:%s" % (ip, port)

        data.append({
            "{#CERT.ID}": make_id(ip, port),
            "{#CERT.NAME}": visible_name,
            "{#CERT.HOSTNAME}": hostname,
            "{#CERT.PORT}": str(port),
            "{#CERT.IP}": ip,
            "{#CERT.PTR_HOSTNAME}": ptr_hostname,
            "{#CERT.RESOLVED_BY_PTR}": resolved_by_ptr
        })

    print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Zabbix LLD expects JSON. On error we return an empty discovery list
        # and write a compact error to stderr for logs/manual debug.
        sys.stderr.write("https_subnet_discovery.py error: %s\n" % exc)
        print("[]")
        sys.exit(0)
