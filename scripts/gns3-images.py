#!/usr/bin/env python3
"""Build the P1 images and register them as GNS3 Docker templates.

1. Builds both images inside the GNS3 VM (Lima instance "gns3") from P1/:
       badass-host   ← P1/_<login>-1_host
       badass-router ← P1/_<login>-2
2. Creates the GNS3 templates host_<login> and routeur_<login> through the
   API, or updates them if they exist (matched by image).
   New nodes dragged from these templates are named like the subject:
       host_<login>-1, host_<login>-2, ...
       routeur_<login>-1, routeur_<login>-2, ...

Run from anywhere:
    scripts/gns3-images.py                 # build + create/update templates
    scripts/gns3-images.py --no-build      # templates only

Nodes that already exist keep the image they were created with: after a
rebuild, delete and re-add them (or rebuild the project) to use the new image.
"""

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def templates(login):
    return [
        {
            "dockerfile": f"P1/_{login}-1_host",
            "template": {
                "template_type": "docker",
                "name": f"host_{login}",
                "image": "badass-host:latest",
                "default_name_format": f"host_{login}-{{0}}",
                "adapters": 2,                 # P2/P3 hosts use eth1
                "console_type": "telnet",
                "start_command": "",           # use the image's CMD
                "symbol": ":/symbols/docker_guest.svg",
                "category": "guest",
                "compute_id": "local",
            },
        },
        {
            "dockerfile": f"P1/_{login}-2",
            "template": {
                "template_type": "docker",
                "name": f"routeur_{login}",
                "image": "badass-router:latest",
                "default_name_format": f"routeur_{login}-{{0}}",
                "adapters": 4,                 # enough for the P3 spine (3 leaves) + spare
                "console_type": "telnet",
                "start_command": "",           # use the image's CMD (starts FRR + shell)
                "symbol": ":/symbols/classic/route_switch_processor.svg",
                "category": "router",
                "compute_id": "local",
            },
        },
    ]


def api(server, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{server}/v2{path}", data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"error: {method} {path} → HTTP {e.code}: {e.read().decode(errors='replace')}")
    except urllib.error.URLError as e:
        sys.exit(f"error: cannot reach GNS3 server at {server}: {e.reason}")
    return json.loads(raw) if raw else None


def build(vm, image, dockerfile):
    print(f"  build {image:<22} ← {dockerfile}")
    cmd = ["limactl", "shell", "--workdir", str(REPO), vm, "--",
           "docker", "build", "-q", "-t", image, "-f", dockerfile, "P1"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"error: build of {image} failed:\n{r.stdout}{r.stderr}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--login", default="asabani", help="login used in file and node names")
    p.add_argument("--server", default="http://192.168.64.2:3080", help="GNS3 server URL")
    p.add_argument("--vm", default="gns3", help="Lima instance running Docker")
    p.add_argument("--no-build", action="store_true", help="only create/update the templates")
    args = p.parse_args()

    items = templates(args.login)
    for it in items:
        if not (REPO / it["dockerfile"]).is_file():
            sys.exit(f"error: {it['dockerfile']} not found")

    if not args.no_build:
        for it in items:
            build(args.vm, it["template"]["image"], it["dockerfile"])

    available = {i["image"] for i in api(args.server, "GET", "/computes/local/docker/images")}
    # Match existing templates by image, so a renamed template is updated
    # in place instead of duplicated.
    existing = {t["image"]: t for t in api(args.server, "GET", "/templates")
                if t.get("template_type") == "docker"}
    for it in items:
        t = it["template"]
        if t["image"] not in available:
            sys.exit(f"error: GNS3 does not see image {t['image']} (build it first)")
        if t["image"] in existing:
            api(args.server, "PUT", f"/templates/{existing[t['image']]['template_id']}", t)
            action = "updated"
        else:
            api(args.server, "POST", "/templates", t)
            action = "created"
        print(f"  {action:<7} template {t['name']:<14} ({t['image']}, {t['adapters']} adapters, "
              f"new nodes: {t['default_name_format'].format('N')})")


if __name__ == "__main__":
    main()
