class AppConfig {
  // Stores shared application configuration.
  AppConfig._(); // Prevents creating instances of this utility class.

  static const String backendBaseUrl = String.fromEnvironment(
    'BACKEND_BASE_URL', // Reads the configured backend address.
    defaultValue: '', // Leaves it empty until configured.
  );

  static const String environment = String.fromEnvironment(
    'APP_ENV', // Reads the application environment.
    defaultValue: 'development', // Uses development by default.
  );

  static const String livekitUrl = String.fromEnvironment(
    'LIVEKIT_URL', // Reads the LiveKit signaling address.
    defaultValue: '', // Does not invent a server address.
  );

  static bool get isBackendConfigured =>
      backendBaseUrl.isNotEmpty; // Checks backend configuration.
}
