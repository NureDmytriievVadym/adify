import 'dart:async';

import 'package:adify_mobile/app.dart';
import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/device/device_files.dart';
import 'package:adify_mobile/core/device/incoming_share.dart';
import 'package:adify_mobile/core/links/pending_link.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/features/auth/sign_in_screen.dart';
import 'package:adify_mobile/features/chats/chat_screen.dart';
import 'package:adify_mobile/features/listings/listing_detail_screen.dart';
import 'package:adify_mobile/features/orders/order_detail_screen.dart';
import 'package:adify_mobile/features/share/share_screen.dart';
import 'package:adify_mobile/features/shell/home_shell.dart';
import 'package:adify_mobile/features/splash/splash_screen.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

/// ADY-063-T2 and T3 through the real app and router: links that Android
/// hands to Adify (route information) and links opened through [PendingLink].
void main() {
  const orderId = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';
  const orderCompact = 'SltsfY6fSgucHS4_SltsfQ';
  const chatId = '9c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a99';
  const chatCompact = 'nB8dDlw6SlOfNx0vW4yamQ';
  const listingId = '0f1b9c1e-0000-4000-8000-000000000101';
  final site = Uri.parse('https://adify.example');

  late FakeOrdersRepository orders;
  late _ChatsById chats;
  late FakeDeviceFiles device;
  late FakeLinkActions actions;
  late PendingLink pending;
  late AuthController auth;

  /// Holds `/auth/refresh` back, to look at the app while it restores.
  Completer<void>? restoreGate;

  setUp(() {
    orders = FakeOrdersRepository(
      orderList: [sampleOrder(id: orderId, listingTitle: 'Disputed banner')],
    );
    chats = _ChatsById();
    device = FakeDeviceFiles();
    actions = FakeLinkActions();
    pending = PendingLink(site: site, actions: actions);
    restoreGate = null;
  });

  /// Starts the app as `main.dart` does. [link] is the link Android started
  /// the app with, if any; a signed-out user can sign in with any credentials.
  Future<void> launch(
    WidgetTester tester, {
    String? link,
    bool signedIn = true,
    bool settle = true,
  }) async {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    if (link != null) {
      tester.binding.platformDispatcher.defaultRouteNameTestValue = link;
      addTearDown(
        tester.binding.platformDispatcher.clearDefaultRouteNameTestValue,
      );
    }

    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((request) async {
        if (request.url.path.endsWith('/auth/refresh')) {
          await restoreGate?.future;
        }
        return http.Response(tokensJson(), 200);
      }),
    );
    auth = AuthController(
      AuthRepository(
        api: api,
        tokens: MemoryTokenStore(signedIn ? 'refresh-1' : null),
      ),
    );
    final incoming = IncomingShare(device);
    await tester.pumpWidget(
      AdifyApp(
        api: api,
        auth: auth,
        theme: ThemeController(MemoryThemeStore()),
        connection: FakeConnection().monitor,
        listings: FakeListingsRepository(),
        chats: chats,
        orders: orders,
        device: device,
        incoming: incoming,
        pendingLink: pending,
        linkActions: actions,
      ),
    );
    unawaited(auth.restoreSession());
    unawaited(incoming.receive());
    if (settle) await tester.pumpAndSettle();
  }

  /// Android delivers a link to the running app (`onNewIntent`).
  Future<void> deliver(WidgetTester tester, String link) async {
    final message = const JSONMethodCodec().encodeMethodCall(
      MethodCall('pushRouteInformation', {'location': link, 'state': null}),
    );
    await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
      'flutter/navigation',
      message,
      (_) {},
    );
    await tester.pumpAndSettle();
  }

  Future<void> signIn(WidgetTester tester) async {
    await tester.enterText(
      find.byKey(const ValueKey('sign-in-email')),
      'olena.marchenko@demo.adify.app',
    );
    await tester.enterText(
      find.byKey(const ValueKey('sign-in-password')),
      'a-password-1',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();
  }

  testWidgets('a dispute email link opens the order', (tester) async {
    await launch(tester, link: '/orders/$orderId');

    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(find.text('Disputed banner'), findsWidgets);
    expect(orders.lastId, orderId);

    // Nothing is below the order, so it offers the way home.
    await tester.tap(find.byTooltip('Home'));
    await tester.pumpAndSettle();
    expect(find.byType(HomeShell), findsOneWidget);
  });

  testWidgets('Android may pass the whole link with a compact web ID', (
    tester,
  ) async {
    await launch(tester, link: 'https://adify.example/orders/$orderCompact');

    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(orders.lastId, orderId);
  });

  testWidgets('a cold start waits for the session before the screen', (
    tester,
  ) async {
    restoreGate = Completer<void>();
    await launch(tester, link: '/orders/$orderId', settle: false);
    await tester.pump();

    expect(find.byType(SplashScreen), findsOneWidget);
    expect(find.byType(OrderDetailScreen), findsNothing);
    expect(orders.detailCalls, 0);
    expect(pending.route, '/orders/$orderId');

    restoreGate!.complete();
    await tester.pumpAndSettle();

    expect(find.byType(SplashScreen), findsNothing);
    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(orders.lastId, orderId);
    expect(pending.route, isNull);
  });

  testWidgets('a signed-out user signs in and lands on the linked order', (
    tester,
  ) async {
    await launch(tester, link: '/orders/$orderCompact', signedIn: false);

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(orders.detailCalls, 0);

    await signIn(tester);

    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(orders.lastId, orderId);
  });

  testWidgets('shared content still comes first; the link opens after it', (
    tester,
  ) async {
    device.shared = SharedContent(files: [sampleDeviceFile()]);
    await launch(tester, link: '/listings/$listingId');

    expect(find.byType(ShareScreen), findsOneWidget);
    expect(find.byType(ListingDetailScreen), findsNothing);

    await tester.tap(find.byTooltip('Cancel'));
    await tester.pumpAndSettle();

    expect(find.byType(ListingDetailScreen), findsOneWidget);
    expect(find.text('Banner on a technology blog'), findsWidgets);
  });

  testWidgets('a link while the app runs opens its screen', (tester) async {
    await launch(tester);
    expect(find.byType(HomeShell), findsOneWidget);

    await deliver(tester, '/chats/$chatCompact');

    expect(tester.widget<ChatScreen>(find.byType(ChatScreen)).chatId, chatId);
  });

  testWidgets('a link to another chat replaces the open one', (tester) async {
    const otherChatId = 'b0b1c2d3-e4f5-4a6b-8c7d-0e1f2a3b4c5d';
    await launch(tester, link: '/chats/$chatId');
    expect(find.text('Message in $chatId'), findsOneWidget);

    await deliver(tester, '/chats/$otherChatId');

    expect(find.text('Message in $otherChatId'), findsOneWidget);
    expect(find.text('Message in $chatId'), findsNothing);

    await tester.enterText(find.byKey(const ValueKey('chat-input')), 'Hello');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('chat-send')));
    await tester.pumpAndSettle();

    expect(chats.sent, [(chatId: otherChatId, text: 'Hello')]);
  });

  testWidgets('a link to another order replaces the open one', (tester) async {
    const otherOrderId = 'b0b1c2d3-e4f5-4a6b-8c7d-0e1f2a3b4c5d';
    orders.orderList.add(
      sampleOrder(id: otherOrderId, listingTitle: 'Second order'),
    );
    await launch(tester, link: '/orders/$orderId');
    expect(find.text('Disputed banner'), findsWidgets);

    await deliver(tester, '/orders/$otherOrderId');

    expect(orders.lastId, otherOrderId);
    expect(find.text('Second order'), findsWidgets);
    expect(find.text('Disputed banner'), findsNothing);
  });

  testWidgets('a link opened through PendingLink, as by a push tap', (
    tester,
  ) async {
    await launch(tester);

    pending.open('https://adify.example/orders/$orderId');
    await tester.pumpAndSettle();

    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(orders.lastId, orderId);
    expect(pending.route, isNull);
  });

  testWidgets('a push tap while signed out waits for sign-in', (tester) async {
    await launch(tester, signedIn: false);

    pending.open('/orders/$orderId');
    await tester.pumpAndSettle();
    expect(find.byType(SignInScreen), findsOneWidget);

    await signIn(tester);

    expect(find.byType(OrderDetailScreen), findsOneWidget);
    expect(orders.lastId, orderId);
  });

  testWidgets('a claimed page the app does not have opens the website', (
    tester,
  ) async {
    await launch(tester, link: '/listings/mine?tab=paused');

    expect(actions.opened.single.toString(), '$site/listings/mine?tab=paused');
    expect(find.byType(HomeShell), findsOneWidget);
    expect(find.byType(ListingDetailScreen), findsNothing);

    await deliver(tester, '/listings/$listingId/edit');
    expect(actions.opened.last.toString(), '$site/listings/$listingId/edit');
    expect(find.byType(HomeShell), findsOneWidget);
  });

  testWidgets('a link with a malformed ID opens the website', (tester) async {
    await launch(tester);

    await deliver(tester, '/orders/abc');

    expect(actions.opened.single.toString(), '$site/orders/abc');
    expect(find.byType(HomeShell), findsOneWidget);
    expect(find.byType(OrderDetailScreen), findsNothing);
    expect(orders.detailCalls, 0);
  });

  testWidgets(
    'the screen a session ended on is not kept for the next sign-in',
    (tester) async {
      await launch(tester, link: '/orders/$orderId');
      expect(find.byType(OrderDetailScreen), findsOneWidget);

      // As when the session expires: the order was shown, not linked to.
      await auth.signOut();
      await tester.pumpAndSettle();
      expect(find.byType(SignInScreen), findsOneWidget);
      expect(pending.route, isNull);

      await signIn(tester);

      expect(find.byType(HomeShell), findsOneWidget);
      expect(find.byType(OrderDetailScreen), findsNothing);
    },
  );

  testWidgets('Share on a listing sends its web link to the share sheet', (
    tester,
  ) async {
    await launch(tester, link: 'https://adify.example/listings/$listingId');

    await tester.tap(find.byTooltip('Share'));
    await tester.pump();

    expect(actions.shared.single.text, '$site/listings/$listingId');
    expect(actions.shared.single.subject, 'Banner on a technology blog');
  });

  testWidgets('screens opened in the app are not treated as links', (
    tester,
  ) async {
    await launch(tester);

    await tester.tap(find.text('Banner on a technology blog').first);
    await tester.pumpAndSettle();

    expect(find.byType(ListingDetailScreen), findsOneWidget);
    // There is a screen below, so the back button shows instead of Home.
    expect(find.byTooltip('Home'), findsNothing);
    expect(actions.opened, isEmpty);
  });
}

/// Gives every chat its own message and records where messages are sent.
class _ChatsById extends FakeChatsRepository {
  final List<({String chatId, String text})> sent = [];

  @override
  Future<ChatThread> thread(String chatId) async => ChatThread(
    chat: sampleChat(id: chatId),
    messages: [sampleMessage(id: 'msg-$chatId', text: 'Message in $chatId')],
  );

  @override
  Future<ChatMessage> sendText(String chatId, String text) {
    sent.add((chatId: chatId, text: text));
    return super.sendText(chatId, text);
  }
}
