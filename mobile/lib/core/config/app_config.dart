import 'dart:io';

import 'package:flutter/foundation.dart';

/// Runtime configuration for the Adify mobile client.
///
/// The API base URL is resolved in this order:
/// 1. `--dart-define=ADIFY_API_BASE_URL=...` (used by CI builds and testers);
/// 2. a development default that reaches the local Compose stack.
class AppConfig {
  const AppConfig({required this.apiBaseUrl});

  /// Base URL of the Adify REST API, including the `/api/v1` prefix.
  final Uri apiBaseUrl;

  static const String _compileTimeBaseUrl = String.fromEnvironment(
    'ADIFY_API_BASE_URL',
  );

  factory AppConfig.fromEnvironment({String override = _compileTimeBaseUrl}) {
    final raw = override.isNotEmpty ? override : defaultApiBaseUrl;
    final uri = Uri.tryParse(raw);
    if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
      throw ArgumentError.value(
        raw,
        'ADIFY_API_BASE_URL',
        'must be an absolute http(s) URL, for example http://10.0.2.2:8000/api/v1',
      );
    }
    return AppConfig(apiBaseUrl: uri);
  }

  /// The Android emulator reaches the host machine's loopback through 10.0.2.2.
  /// Physical devices should use `adb reverse tcp:8000 tcp:8000` and override
  /// the URL with `http://localhost:8000/api/v1`.
  static String get defaultApiBaseUrl => !kIsWeb && Platform.isAndroid
      ? 'http://10.0.2.2:8000/api/v1'
      : 'http://localhost:8000/api/v1';
}
