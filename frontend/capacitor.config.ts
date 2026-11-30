/**
 * Capacitor-Konfiguration für PrintLab Mobile Apps (Android & iOS).
 *
 * Erzeugt native Mobile-Wrapper rund um das gebaute Web-Frontend in ``../static``.
 * Anleitung: docs/MOBILE-APP.md
 */
const config = {
  appId: 'de.printlab.app',
  appName: 'PrintLab',
  webDir: '../static',
  server: {
    androidScheme: 'https',
    iosScheme: 'https',
  },
  plugins: {
    PushNotifications: {
      presentationOptions: ['badge', 'sound', 'alert'],
    },
    SplashScreen: {
      launchAutoHide: true,
      backgroundColor: '#0c0e12',
    },
  },
};

export default config;
