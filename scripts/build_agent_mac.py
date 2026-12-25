"""Build a local, checkout-bound macOS launcher using this Python environment."""
import os
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "output/Discovery One Agent.app"


def build():
    subprocess.run([sys.executable, "-c", "import app.agent_bridge, langgraph.graph"], cwd=ROOT, check=True)
    APP.parent.mkdir(exist_ok=True)
    command = f"cd {shlex.quote(str(ROOT))} && "
    if os.getenv("DISCOVERY_CLAUDE_USER_SETTINGS") == "1":
        command += "DISCOVERY_CLAUDE_USER_SETTINGS=1 "
    command += f"{shlex.quote(sys.executable)} -m app.agent_bridge </dev/null >/dev/null 2>&1 &"
    command = command.replace("\\", "\\\\").replace('"', '\\"')
    source = f'''on startBridge()
    do shell script "{command}"
end startBridge
on run
    my startBridge()
end run
on open location address
    if address is "discovery-agent://open" then my startBridge()
end open location'''
    subprocess.run(["osacompile", "-o", str(APP), "-e", source], check=True)
    plist = APP / "Contents/Info.plist"
    data = plistlib.loads(plist.read_bytes())
    data.update(CFBundleIdentifier="io.github.bruceyan1028.discovery.agent",
                CFBundleURLTypes=[{"CFBundleURLSchemes": ["discovery-agent"], "CFBundleTypeRole": "Viewer"}])
    plist.write_bytes(plistlib.dumps(data))
    subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True)


if __name__ == "__main__":
    build()
