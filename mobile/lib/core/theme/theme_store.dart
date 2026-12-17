import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Persists the user's appearance choice between launches.
abstract interface class ThemeStore {
  Future<ThemeMode?> read();

  Future<void> write(ThemeMode mode);
}

/// Stores the choice in ordinary preferences: it is a display setting, not a
/// secret, so it does not belong in the Keystore.
class PreferencesThemeStore implements ThemeStore {
  PreferencesThemeStore([SharedPreferencesAsync? preferences])
    : _preferences = preferences ?? SharedPreferencesAsync();

  static const String _key = 'adify.theme_mode';

  final SharedPreferencesAsync _preferences;

  @override
  Future<ThemeMode?> read() async {
    final name = await _preferences.getString(_key);
    for (final mode in ThemeMode.values) {
      if (mode.name == name) return mode;
    }
    return null;
  }

  @override
  Future<void> write(ThemeMode mode) => _preferences.setString(_key, mode.name);
}
