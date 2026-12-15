import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/account.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/chats/chats_refresh.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/features/auth/sign_in_screen.dart';
import 'package:adify_mobile/features/chats/chat_screen.dart';
import 'package:adify_mobile/features/chats/chats_screen.dart';
import 'package:adify_mobile/features/listings/listing_detail_screen.dart';
import 'package:adify_mobile/features/listings/listings_screen.dart';
import 'package:adify_mobile/features/orders/order_detail_screen.dart';
import 'package:adify_mobile/features/orders/orders_screen.dart';
import 'package:adify_mobile/features/profile/profile_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

/// Rotation and dark mode are layout tests: pump the real screens at phone
/// portrait, phone landscape, and small-phone sizes in both brightnesses and
/// fail if Flutter reports an overflow.
void main() {
  ThemeData themeFor(Brightness brightness) =>
      brightness == Brightness.dark ? AppTheme.dark() : AppTheme.light();

  Widget signIn(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: SignInScreen(
      onSubmit: ({required email, required password}) async {},
    ),
  );

  Widget profile(ThemeController theme, Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: ProfileScreen(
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

  Widget browse(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: ListingsScreen(
      repository: FakeListingsRepository(),
      onOpenListing: (_) {},
    ),
  );

  Widget detail(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: ListingDetailScreen(
      listingId: sampleListing().id,
      repository: FakeListingsRepository(),
    ),
  );

  Widget chatsList(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: ChatsScreen(
      repository: FakeChatsRepository(
        unreadSummary: const UnreadSummary(count: 2, byChat: {'chat-1': 2}),
      ),
      refresh: ChatsRefresh(),
      onOpenChat: (_) {},
      onBrowse: () {},
    ),
  );

  Widget ordersList(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: OrdersScreen(repository: FakeOrdersRepository(), onOpenOrder: (_) {}),
  );

  Widget orderDetail(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: OrderDetailScreen(
      orderId: sampleOrder().id,
      repository: FakeOrdersRepository(),
      onOpenChat: (_) {},
    ),
  );

  Widget chat(Brightness brightness) => MaterialApp(
    theme: themeFor(brightness),
    home: ChatScreen(
      chatId: 'chat-1',
      viewerId: 'me',
      repository: FakeChatsRepository(),
      refresh: ChatsRefresh(),
      pickAttachments: ({required remaining}) async => const [],
      openAttachment: ({
        required filename,
        required contentType,
        required bytes,
      }) async {},
    ),
  );

  Future<void> pumpAt(WidgetTester tester, Size size, Widget widget) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(widget);
    await tester.pumpAndSettle();
  }

  const sizes = [Size(360, 640), Size(640, 360), Size(320, 480)];

  for (final brightness in Brightness.values) {
    for (final size in sizes) {
      final label = '${size.width.toInt()}x${size.height.toInt()}';

      testWidgets('sign-in fits $label in ${brightness.name}', (tester) async {
        await pumpAt(tester, size, signIn(brightness));

        expect(tester.takeException(), isNull);
        final context = tester.element(find.byType(Scaffold).first);
        expect(Theme.of(context).brightness, brightness);
      });

      testWidgets('profile fits $label in ${brightness.name}', (tester) async {
        await pumpAt(
          tester,
          size,
          profile(ThemeController(MemoryThemeStore()), brightness),
        );

        expect(tester.takeException(), isNull);
      });

      testWidgets('browse fits $label in ${brightness.name}', (tester) async {
        await pumpAt(tester, size, browse(brightness));

        expect(tester.takeException(), isNull);
        expect(find.text('Banner on a technology blog'), findsOneWidget);
      });

      testWidgets('detail fits $label in ${brightness.name}', (tester) async {
        await pumpAt(tester, size, detail(brightness));

        expect(tester.takeException(), isNull);
        expect(find.text('Banner on a technology blog'), findsOneWidget);
      });

      testWidgets('chats list fits $label in ${brightness.name}', (
        tester,
      ) async {
        await pumpAt(tester, size, chatsList(brightness));

        expect(tester.takeException(), isNull);
        expect(find.text('Digital Daily'), findsOneWidget);
      });

      testWidgets('chat fits $label in ${brightness.name}', (tester) async {
        await pumpAt(tester, size, chat(brightness));

        expect(tester.takeException(), isNull);
        expect(find.text('Hello there'), findsOneWidget);
      });

      testWidgets('orders list fits $label in ${brightness.name}', (
        tester,
      ) async {
        await pumpAt(tester, size, ordersList(brightness));

        expect(tester.takeException(), isNull);
        expect(find.text('In progress'), findsOneWidget);
      });

      testWidgets('order detail fits $label in ${brightness.name}', (
        tester,
      ) async {
        await pumpAt(tester, size, orderDetail(brightness));

        expect(tester.takeException(), isNull);
        expect(find.text('Banner on a technology blog'), findsOneWidget);
      });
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
      profile(controller, Brightness.light),
    );

    await tester.tap(find.text('Dark'));
    await tester.pumpAndSettle();

    expect(controller.mode, ThemeMode.dark);
    expect(store.mode, ThemeMode.dark);
    expect(tester.takeException(), isNull);
  });
}
