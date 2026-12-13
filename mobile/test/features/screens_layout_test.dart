import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/account.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/features/auth/sign_in_screen.dart';
import 'package:adify_mobile/features/home/home_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

/// Rotation and dark mode are layout tests: pump the real screens at phone
/// portrait, phone landscape, and small-phone sizes in both brightnesses and
/// fail if Flutter reports an overflow.
void main() {
  Widget signIn(Brightness brightness) => MaterialApp(
    theme: brightness == Brightness.dark ? AppTheme.dark() : AppTheme.light(),
    home: SignInScreen(
      onSubmit: ({required email, required password}) async {},
    ),
  );

  Widget home(ThemeController theme, Brightness brightness) => MaterialApp(
    theme: brightness == Brightness.dark ? AppTheme.dark() : AppTheme.light(),
    home: HomeScreen(
      account: Account.fromJson(accountJson()),
      apiBaseUrl: Uri.parse('http://10.0.2.2:8000/api/v1'),
      api: ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1'),
        httpClient: MockClient(
          (_) async => http.Response('{"status":"ok"}', 200),
        ),
      ),
      theme: theme,
      onSignOut: () async {},
    ),
  );

  Future<void> pumpAt(WidgetTester tester, Size size, Widget widget) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(widget);
    await tester.pump();
  }

  const sizes = [Size(360, 640), Size(640, 360), Size(320, 480)];

  for (final brightness in Brightness.values) {
    for (final size in sizes) {
      testWidgets(
        'sign-in fits ${size.width.toInt()}x${size.height.toInt()} in ${brightness.name}',
        (tester) async {
          await pumpAt(tester, size, signIn(brightness));

          expect(tester.takeException(), isNull);
          final context = tester.element(find.byType(Scaffold).first);
          expect(Theme.of(context).brightness, brightness);
        },
      );

      testWidgets(
        'home fits ${size.width.toInt()}x${size.height.toInt()} in ${brightness.name}',
        (tester) async {
          await pumpAt(
            tester,
            size,
            home(ThemeController(MemoryThemeStore()), brightness),
          );

          expect(tester.takeException(), isNull);
        },
      );
    }
  }

  testWidgets('the appearance selector changes and persists the theme', (
    tester,
  ) async {
    final store = MemoryThemeStore();
    final controller = ThemeController(store);
    await pumpAt(
      tester,
      const Size(800, 600),
      home(controller, Brightness.light),
    );

    await tester.tap(find.text('Dark'));
    await tester.pumpAndSettle();

    expect(controller.mode, ThemeMode.dark);
    expect(store.mode, ThemeMode.dark);
    expect(tester.takeException(), isNull);
  });
}
