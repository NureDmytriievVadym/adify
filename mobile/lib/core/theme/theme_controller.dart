import 'package:material_ui/material_ui.dart';

import 'theme_store.dart';

/// Appearance state for the whole app: system by default, or an explicit
/// light or dark choice. The selection survives a restart.
class ThemeController extends ChangeNotifier {
  ThemeController(this._store);

  final ThemeStore _store;

  ThemeMode _mode = ThemeMode.system;

  ThemeMode get mode => _mode;

  Future<void> load() async {
    try {
      final stored = await _store.read();
      if (stored != null && stored != _mode) {
        _mode = stored;
        notifyListeners();
      }
    } catch (_) {
      // A broken preference must not stop the app from starting.
    }
  }

  Future<void> setMode(ThemeMode mode) async {
    if (mode == _mode) return;
    _mode = mode;
    notifyListeners();
    try {
      await _store.write(mode);
    } catch (_) {
      // The in-memory choice still applies for this run.
    }
  }
}
