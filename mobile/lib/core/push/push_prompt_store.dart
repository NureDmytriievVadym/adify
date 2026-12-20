import 'package:shared_preferences/shared_preferences.dart';

/// Remembers that Adify has asked for the notification permission, so that it
/// asks once per install (ADY-060). After a "Don't allow", the Profile tab
/// explains how to turn notifications on.
abstract interface class PushPromptStore {
  Future<bool> asked();

  Future<void> markAsked();
}

class PreferencesPushPromptStore implements PushPromptStore {
  PreferencesPushPromptStore([SharedPreferencesAsync? preferences])
    : _preferences = preferences ?? SharedPreferencesAsync();

  static const String _key = 'adify.push_permission_asked';

  final SharedPreferencesAsync _preferences;

  @override
  Future<bool> asked() async => await _preferences.getBool(_key) ?? false;

  @override
  Future<void> markAsked() => _preferences.setBool(_key, true);
}
