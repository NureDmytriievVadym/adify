import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/core/theme/theme_store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

class _BrokenThemeStore implements ThemeStore {
  @override
  Future<ThemeMode?> read() async => throw Exception('storage unavailable');

  @override
  Future<void> write(ThemeMode mode) async => throw Exception('storage full');
}

void main() {
  test('defaults to the system theme', () {
    final controller = ThemeController(MemoryThemeStore());

    expect(controller.mode, ThemeMode.system);
  });

  test('load restores a saved choice and notifies', () async {
    final store = MemoryThemeStore(ThemeMode.dark);
    final controller = ThemeController(store);
    var notifications = 0;
    controller.addListener(() => notifications++);

    await controller.load();

    expect(controller.mode, ThemeMode.dark);
    expect(notifications, 1);
  });

  test('an empty preference keeps the system default', () async {
    final controller = ThemeController(MemoryThemeStore());

    await controller.load();

    expect(controller.mode, ThemeMode.system);
  });

  test('setMode applies, notifies, and persists', () async {
    final store = MemoryThemeStore();
    final controller = ThemeController(store);
    var notifications = 0;
    controller.addListener(() => notifications++);

    await controller.setMode(ThemeMode.light);

    expect(controller.mode, ThemeMode.light);
    expect(store.mode, ThemeMode.light);
    expect(store.writes, 1);
    expect(notifications, 1);
  });

  test('setting the same mode writes nothing', () async {
    final store = MemoryThemeStore();
    final controller = ThemeController(store);

    await controller.setMode(ThemeMode.system);

    expect(store.writes, 0);
  });

  test('a broken preference store never blocks the app', () async {
    final controller = ThemeController(_BrokenThemeStore());

    await controller.load();
    expect(controller.mode, ThemeMode.system);

    await controller.setMode(ThemeMode.dark);
    expect(controller.mode, ThemeMode.dark);
  });
}
