import 'dart:io';

import 'package:flutter/foundation.dart';

/// Runtime configuration for the Adify mobile client.
///
/// Each URL is resolved in this order:
/// 1. a `--dart-define` (used by CI builds and testers):
///    `ADIFY_API_BASE_URL` for the API, `ADIFY_WEB_BASE_URL` for the website;
/// 2. a development default that reaches the local Compose stack.
class AppConfig {
  const AppConfig({required this.apiBaseUrl, required this.webBaseUrl});

  /// Base URL of the Adify REST API, including the `/api/v1` prefix.
  final Uri apiBaseUrl;

  /// Origin of the Adify website (ADY-063). Shared listing links point here,
  /// links whose host is this one open in the app, and pages the app does not
  /// have open here in a browser. Its host must be the `ADIFY_LINK_HOST` the
  /// APK was built with, or Android will not send the links to Adify.
  final Uri webBaseUrl;

  static const String _compileTimeBaseUrl = String.fromEnvironment(
    'ADIFY_API_BASE_URL',
  );
  static const String _compileTimeWebUrl = String.fromEnvironment(
    'ADIFY_WEB_BASE_URL',
  );

  factory AppConfig.fromEnvironment({
    String override = _compileTimeBaseUrl,
    String webOverride = _compileTimeWebUrl,
  }) {
    return AppConfig(
      apiBaseUrl: _parse(
        override.isNotEmpty ? override : defaultApiBaseUrl,
        'ADIFY_API_BASE_URL',
        'http://10.0.2.2:8000/api/v1',
      ),
      webBaseUrl: _origin(
        _parse(
          webOverride.isNotEmpty ? webOverride : defaultWebBaseUrl,
          'ADIFY_WEB_BASE_URL',
          'https://adify.example',
        ),
      ),
    );
  }

  static Uri _parse(String raw, String name, String example) {
    final uri = Uri.tryParse(raw);
    if (uri == null ||
        !(uri.scheme == 'http' || uri.scheme == 'https') ||
        uri.host.isEmpty) {
      throw ArgumentError.value(
        raw,
        name,
        'must be an absolute http(s) URL, for example $example',
      );
    }
    return uri;
  }

  /// Links are built by appending a path, so only the origin is kept.
  static Uri _origin(Uri uri) => Uri(
    scheme: uri.scheme,
    host: uri.host,
    port: uri.hasPort ? uri.port : null,
  );

  /// The Android emulator reaches the host machine's loopback through 10.0.2.2.
  /// Physical devices should use `adb reverse tcp:8000 tcp:8000` and override
  /// the URL with `http://localhost:8000/api/v1`.
  static String get defaultApiBaseUrl => _onAndroid
      ? 'http://10.0.2.2:8000/api/v1'
      : 'http://localhost:8000/api/v1';

  /// The SvelteKit dev server of the local Compose stack.
  static String get defaultWebBaseUrl =>
      _onAndroid ? 'http://10.0.2.2:5173' : 'http://localhost:5173';

  static bool get _onAndroid => !kIsWeb && Platform.isAndroid;
}
