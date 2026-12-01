# Phone pairing on any trusted Wi-Fi or hotspot

The Android APK no longer needs a rebuild when the laptop's LAN address changes.

1. Connect the phone and laptop to the same trusted Wi-Fi or the laptop's Windows Mobile Hotspot.
2. If the network changed, stop the old FastAPI process and run `./scripts/run-backend-lan.ps1` from PowerShell at the repository root. The script detects the current laptop address, recreates LiveKit with that address, and starts FastAPI with matching pairing settings.
3. Keep the PowerShell window open while testing. Use `-SkipLiveKitRestart` only when you deliberately manage a correctly configured LiveKit server yourself.
4. Open the dashboard's **Live Stream** page. In **Pair phone**, scan the QR code on the Android app: **Settings → Connection → Scan pairing QR code**.
5. Sign in and start the camera normally.

The QR code contains only the FastAPI and LiveKit addresses. It does not contain a password, JWT, LiveKit access token, or session ID.

If campus Wi-Fi isolates devices, use the laptop Mobile Hotspot instead. For a stable cross-network demonstration later, enter Tailscale HTTPS/WSS endpoints manually on the same Connection screen; no APK rebuild is required.
