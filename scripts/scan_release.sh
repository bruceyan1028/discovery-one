#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) platform=darwin_arm64; digest=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5 ;;
  Linux-x86_64) platform=linux_x64; digest=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb ;;
  *) echo "Unsupported scanner platform" >&2; exit 1 ;;
esac
cd "$tmp"
curl -fsSL --retry 3 --max-time 120 "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_${platform}.tar.gz" -o scanner.tar.gz
echo "$digest  scanner.tar.gz" | shasum -a 256 -c -
tar -xzf scanner.tar.gz gitleaks
cd - >/dev/null
if [[ "$1" == --history ]]; then
  "$tmp/gitleaks" git --redact --config .gitleaks.toml --log-opts="--all --full-history -m" .
else
  python3 scripts/pages_privacy.py "$1"
  "$tmp/gitleaks" dir --redact --config .gitleaks.toml "$1"
fi
