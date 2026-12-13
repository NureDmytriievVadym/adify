import 'dart:convert';

import 'package:adify_mobile/core/auth/token_store.dart';
import 'package:adify_mobile/core/theme/theme_store.dart';
import 'package:material_ui/material_ui.dart';

/// In-memory stand-in for the Android Keystore.
class MemoryTokenStore implements TokenStore {
  MemoryTokenStore([this.token]);

  String? token;

  @override
  Future<void> clear() async => token = null;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String value) async => token = value;
}

/// In-memory stand-in for the preferences-backed theme store.
class MemoryThemeStore implements ThemeStore {
  MemoryThemeStore([this.mode]);

  ThemeMode? mode;
  int writes = 0;

  @override
  Future<ThemeMode?> read() async => mode;

  @override
  Future<void> write(ThemeMode value) async {
    mode = value;
    writes++;
  }
}

/// The account payload returned by `/auth/sign-in` and `/auth/refresh`.
Map<String, dynamic> accountJson({String role = 'customer'}) => {
  'id': '0f1b9c1e-0000-4000-8000-000000000001',
  'display_name': 'Olena Marchenko',
  'public_slug': null,
  'email': 'olena.marchenko@demo.adify.app',
  'phone': '+380671234567',
  'role': role,
  'status': 'active',
  'email_verified': true,
  'phone_verified': true,
  'created_at': '2026-01-01T00:00:00Z',
};

/// A `TokenResponse` with `token_delivery: body`.
String tokensJson({
  String access = 'access-1',
  String refresh = 'refresh-1',
  int expiresIn = 900,
  String role = 'customer',
}) => jsonEncode({
  'access_token': access,
  'token_type': 'bearer',
  'expires_in': expiresIn,
  'refresh_token': refresh,
  'account': accountJson(role: role),
});
