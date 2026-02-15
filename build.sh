#!/bin/bash
set -e

echo "=== MeetScribe Build (macOS) ==="
echo

echo "[1/2] Installing PyInstaller..."
python3 -m pip install pyinstaller

echo
echo "[2/2] Building MeetScribe..."
python3 -m PyInstaller meetscribe_mac.spec --noconfirm

echo
echo "=== Build complete ==="
echo "Output: dist/MeetScribe.app"
