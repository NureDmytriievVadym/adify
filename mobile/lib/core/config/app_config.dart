import 'dart:io';

import 'package:flutter/foundation.dart';

/// Runtime configuration for the Adify mobile client.
///
/// Each URL is resolved in this order:
/// 1. a `--dart-define` (used by CI builds and testers):
///    `ADIFY_API_BASE_URL` for the API, `ADIFY_WEB_BASE_URL` for the website;
/// 2. a development default that reaches the local Compose stack.
///
/// Push notifications (ADY-060) need the Firebase project of the build, passed
/// as four `--dart-define`s; see [FirebaseConfig]. Without them push is off.
class AppConfig {
  const AppConfig({
    required this.apiBaseUrl,
    required this.webBaseUrl,
    this.firebase,
  });

  /// Base URL of the Adify REST API, including the `/api/v1` prefix.
  final Uri apiBaseUrl;

  /// Origin of the Adify website (ADY-063). Shared listing links point here,
  /// links whose host is this one open in the app, and pages the app does not
  /// have open here in a browser. Its host must be the `ADIFY_LINK_HOST` the
  /// APK was built with, or Android will not send the links to Adify.
  final Uri webBaseUrl;

  /// The Firebase project that sends push notifications, or `null` when the
  /// build has none: the app then never touches Firebase.
  final FirebaseConfig? firebase;

  static const String _compileTimeBaseUrl = String.fromEnvironment(
    'ADIFY_API_BASE_URL',
  );
  static const String _compileTimeWebUrl = String.fromEnvironment(
    'ADIFY_WEB_BASE_URL',
  );

  factory AppConfig.fromEnvironment({
    String override = _compileTimeBaseUrl,
    String webOverride = _compileTimeWebUrl,
    Map<String, String> firebase = FirebaseConfig.compileTime,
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
      firebase: FirebaseConfig.fromDefines(firebase),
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

/// The Firebase options of the build (ADY-060), from `--dart-define`s instead
/// of `google-services.json`, which is not in the repository.
///
/// All four come from the Android app `app.adify.android` in the Firebase
/// console (Project settings → Your apps → SDK setup and configuration).
class FirebaseConfig {
  const FirebaseConfig({
    required this.apiKey,
    required this.appId,
    required this.projectId,
    required this.senderId,
  });

  /// `ADIFY_FIREBASE_API_KEY`: the `current_key` of the Android app.
  final String apiKey;

  /// `ADIFY_FIREBASE_APP_ID`: `1:<sender>:android:<hash>`.
  final String appId;

  /// `ADIFY_FIREBASE_PROJECT_ID`: the project the backend's service account
  /// (`ADIFY_FCM_SERVICE_ACCOUNT`) belongs to.
  final String projectId;

  /// `ADIFY_FIREBASE_SENDER_ID`: the project number.
  final String senderId;

  static const List<String> names = [
    'ADIFY_FIREBASE_API_KEY',
    'ADIFY_FIREBASE_APP_ID',
    'ADIFY_FIREBASE_PROJECT_ID',
    'ADIFY_FIREBASE_SENDER_ID',
  ];

  /// The values the build was compiled with; empty when not passed.
  static const Map<String, String> compileTime = {
    'ADIFY_FIREBASE_API_KEY': String.fromEnvironment('ADIFY_FIREBASE_API_KEY'),
    'ADIFY_FIREBASE_APP_ID': String.fromEnvironment('ADIFY_FIREBASE_APP_ID'),
    'ADIFY_FIREBASE_PROJECT_ID': String.fromEnvironment(
      'ADIFY_FIREBASE_PROJECT_ID',
    ),
    'ADIFY_FIREBASE_SENDER_ID': String.fromEnvironment(
      'ADIFY_FIREBASE_SENDER_ID',
    ),
  };

  /// `null` when none of the four is set. Some but not all of them is a broken
  /// build command, and fails as loudly as a bad URL does.
  static FirebaseConfig? fromDefines(Map<String, String> defines) {
    String value(String name) => (defines[name] ?? '').trim();
    final missing = [
      for (final name in names)
        if (value(name).isEmpty) name,
    ];
    if (missing.length == names.length) return null;
    if (missing.isNotEmpty) {
      throw ArgumentError(
        'Push needs all of ${names.join(', ')}; missing ${missing.join(', ')}. '
        'Pass all four --dart-defines, or none to build without push.',
      );
    }
    return FirebaseConfig(
      apiKey: value(names[0]),
      appId: value(names[1]),
      projectId: value(names[2]),
      senderId: value(names[3]),
    );
  }
}
