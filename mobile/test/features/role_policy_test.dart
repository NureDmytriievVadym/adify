import 'dart:io';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/account.dart';
import 'package:adify_mobile/core/chats/chats_refresh.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/features/shell/home_shell.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

/// UI-007 / FR-117: moderator and administrator functions live on the web only.
/// The Android client must expose the same participant tabs to every role.
void main() {
  Widget harness(String role) => MaterialApp(
    theme: AppTheme.light(),
    home: HomeShell(
      account: Account.fromJson(accountJson(role: role)),
      api: ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1'),
        httpClient: MockClient(
          (_) async => http.Response('{"status":"ok"}', 200),
        ),
      ),
      apiBaseUrl: Uri.parse('http://10.0.2.2:8000/api/v1'),
      repository: FakeListingsRepository(),
      chats: FakeChatsRepository(),
      chatsRefresh: ChatsRefresh(),
      orders: FakeOrdersRepository(),
      theme: ThemeController(MemoryThemeStore()),
      onSignOut: () async {},
      onOpenListing: (_) {},
      onOpenChat: (_) {},
      onOpenOrder: (_) {},
    ),
  );

  for (final role in ['administrator', 'moderator']) {
    testWidgets('the $role account gets the same four participant tabs', (
      tester,
    ) async {
      await tester.pumpWidget(harness(role));
      await tester.pumpAndSettle();

      expect(find.byType(NavigationDestination), findsNWidgets(4));
      for (final label in ['Browse', 'Chats', 'Orders', 'Profile']) {
        expect(find.text(label), findsOneWidget);
      }
      expect(find.text('Banner on a technology blog'), findsOneWidget);

      for (final forbidden in [
        'Admin panel',
        'Moderation queue',
        'Staff',
        'Audit log',
        'Reports',
      ]) {
        expect(find.textContaining(forbidden), findsNothing);
      }

      for (final label in ['Chats', 'Orders', 'Profile', 'Browse']) {
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
        expect(find.byType(NavigationDestination), findsNWidgets(4));
        expect(find.textContaining('Admin panel'), findsNothing);
        expect(find.textContaining('Moderation'), findsNothing);
      }
    });
  }

  test('the router declares only participant routes', () {
    final source = File('lib/core/router/app_router.dart').readAsStringSync();
    final paths = RegExp(r"path:\s*(?:'([^']*)'|AppRoutes\.(\w+))")
        .allMatches(source)
        .map((match) => match.group(1) ?? 'AppRoutes.${match.group(2)}')
        .toSet();

    expect(paths, {
      'AppRoutes.home',
      '/listings/:id',
      '/chats/:id',
      '/orders/:id',
      'AppRoutes.signIn',
    });
  });
}
