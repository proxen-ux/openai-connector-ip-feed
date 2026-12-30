#!/usr/bin/env python3
"""Mirror only the official OpenAI connector IPv4 prefixes, fail closed on invalid updates."""
import datetime
import ipaddress
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlparse

SOURCE = "https://openai.com/chatgpt-connectors.json"
FEED = Path("openai-connectors-ipv4.txt")
STATUS = Path("status.json")

class OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in {"openai.com", "www.openai.com"} or parsed.path != "/chatgpt-connectors.json":
            raise ValueError("Unexpected source redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def parse_net(value):
    net = ipaddress.IPv4Network(value, strict=True)
    if not net.is_global or net.prefixlen < 16:
        raise ValueError(f"Unexpected prefix: {net}")
    return net

with urllib.request.build_opener(OfficialRedirect()).open(
    urllib.request.Request(SOURCE, headers={"Accept": "application/json", "User-Agent": "OpenAI-connector-IP-feed/1.0"}),
    timeout=30
) as response:
    raw = response.read(2_000_001)
if len(raw) > 2_000_000:
    raise ValueError("Response too large")
data = json.loads(raw)
entries = data["prefixes"]
if not isinstance(entries, list):
    raise ValueError("Unexpected schema")
nets = {parse_net(item["ipv4Prefix"]) for item in entries if "ipv4Prefix" in item}
if not 100 <= len(nets) <= 2000 or sum(n.num_addresses for n in nets) > 250_000:
    raise ValueError("Unexpected list size")
if FEED.exists():
    previous = {parse_net(line) for line in FEED.read_text().splitlines() if line.strip()}
    if len(previous.symmetric_difference(nets)) > max(50, len(previous)//2):
        raise ValueError("Large change; manual verification required")
output = "".join(str(n.network_address if n.prefixlen == 32 else n) + "\n" for n in sorted(nets))
FEED.write_text(output, encoding="utf-8")
STATUS.write_text(json.dumps({
    "source": SOURCE,
    "ipv4_prefix_count": len(nets),
    "source_creation_time": data.get("creationTime"),
    "last_successful_check_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()
}, indent=2) + "\n", encoding="utf-8")
print(f"Validated {len(nets)} IPv4 prefixes")
