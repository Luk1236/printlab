# Mobile Apps (iOS & Android mit Capacitor)

Mit der vorbereiteten Konfiguration in `frontend/capacitor.config.ts` lässt sich das PrintLab-Frontend inklusive Mobile-Bottom-Navigation (`MobileBottomNav.tsx`), Kiosk-Steuerung und Actionable Web-Push direkt als native **Android- (APK/AAB)** oder **iOS-App** verpacken.

## Voraussetzungen

- Node.js 20+
- Für Android: Android Studio & Android SDK
- Für iOS: macOS mit Xcode & CocoaPods

## Einrichtung in `frontend/`

1. Web-Assets bauen (erzeugt `static/`):
   ```bash
   cd frontend
   npm run build
   ```

2. Capacitor einmalig im Frontend installieren (optional außerhalb des Docker-Images):
   ```bash
   npm install @capacitor/core @capacitor/cli @capacitor/android @capacitor/ios
   npx cap sync
   ```

3. Zielplattform öffnen & bauen:
   - Android: `npx cap open android` (Build -> Build APK)
   - iOS: `npx cap open ios` (Xcode Archive / TestFlight)

## Fernzugriff ohne Cloud (Tailscale)

Verbinde dein Smartphone mit demselben Tailscale-Netz wie den Raspberry Pi und trage als Server-Adresse im App-Start (oder `server.url` in `capacitor.config.ts`) deine MagicDNS-/HTTPS-URL ein (z. B. `https://admin.tailnet-xxxx.ts.net`). Dadurch bleiben MQTT, Kamera-Streams, Not-Halt und Spulen-Scanner vollständig in deinem eigenen Netz.
