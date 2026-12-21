import 'dart:async';

import 'package:adify_mobile/app.dart';
import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/device/incoming_share.dart';
import 'package:adify_mobile/core/links/pending_link.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/push/push_controller.dart';
import 'package:adify_mobile/core/push/push_service.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:adify_mobile/features/chats/chat_screen.dart';
import 'package:adify_mobile/features/listings/listings_screen.dart';
import 'package:adify_mobile/features/orders/order_detail_screen.dart';
import 'package:adify_mobile/features/orders/order_status_badge.dart';
import 'package:adify_mobile/features/profile/profile_screen.dart';
import 'package:adify_mobile/features/shell/home_shell.dart';
import 'package:adify_mobile/features/splash/splash_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';
import '../support/lifecycle.dart';

/// ADY-060-T4 and T5 through the real app and router, as `main.dart` wires
/// them: tapped pushes land on their screens, and a denied permission leaves
/// the app usable and explained on the Profile tab.
void main() {
  const orderId = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';
  const chatId = '9c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a99';

  late FakePushService service;
  late FakeOrdersRepository orders;
  late FakeChatsRepository chats;
  late PendingLink pending;
  late AuthController auth;
  late PushController push;
  late List<http.Request> requests;

  /// Holds `/auth/refresh` back, to look at the app while it restores.
  Completer<void>? restoreGate;

  setUp(() {
    service = FakePushService();
    orders = FakeOrdersRepository(
      orderList: [sampleOrder(id: orderId, listingTitle: 'Disputed banner')],
    );
    chats = FakeChatsRepository();
    pending = PendingLink(site: Uri.parse('https://adify.example'));
    requests = [];
    restoreGate = null;
  });

  Future<void> launch(
    WidgetTester tester, {
    PushService? pushService,
    bool signedIn = true,
    bool settle = true,
  }) async {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((request) async {
        requests.add(request);
        final path = request.url.path;
        if (path.contains('/push-devices') || path.endsWith('/sign-out')) {
          return http.Response('', 204);
        }
        if (path.endsWith('/auth/refresh')) await restoreGate?.future;
        return http.Response(tokensJson(), 200);
      }),
    );
    auth = AuthController(
      AuthRepository(
        api: api,
        tokens: MemoryTokenStore(signedIn ? 'refresh-1' : null),
      ),
    );
    api.accessTokenProvider = auth.accessToken;
    push = PushController(
      service: pushService ?? service,
      api: api,
      auth: auth,
      links: pending,
      prompts: MemoryPushPromptStore(),
    );
    final device = FakeDeviceFiles();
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
        incoming: IncomingShare(device),
        pendingLink: pending,
        linkActions: FakeLinkActions(),
        push: push,
      ),
    );
    unawaited(auth.restoreSession());
    unawaited(push.start());
    if (settle) await tester.pumpAndSettle();
  }

  Future<void> openProfile(WidgetTester tester) async {
    await tester.tap(find.byIcon(Icons.person_outline));
    await tester.pumpAndSettle();
    expect(find.byType(ProfileScreen), findsOneWidget);
  }

  Finder status() => find.byKey(const ValueKey('notifications-status'));

  Finder hint() => find.byKey(const ValueKey('notifications-hint'));

  group('taps', () {
    testWidgets('a reminder that started Adify opens the order after restore', (
      tester,
    ) async {
      service.launch = const PushMessage(
        title: 'Evidence due tomorrow',
        kind: 'dispute_evidence_reminder',
        link: '/orders/$orderId',
      );
      restoreGate = Completer<void>();
      await launch(tester, settle: false);
      await tester.pump();

      expect(find.byType(SplashScreen), findsOneWidget);
      expect(orders.detailCalls, 0);

      restoreGate!.complete();
      await tester.pumpAndSettle();

      expect(find.byType(OrderDetailScreen), findsOneWidget);
      expect(find.text('Disputed banner'), findsWidgets);
      expect(orders.lastId, orderId);
    });

    testWidgets('a chat push tapped in the background goes over the order', (
      tester,
    ) async {
      await launch(tester);
      pending.open('/orders/$orderId');
      await tester.pumpAndSettle();
      expect(find.byType(OrderDetailScreen), findsOneWidget);

      service.tapInBackground(
        const PushMessage(kind: 'chat_message', link: '/chats/$chatId'),
      );
      await tester.pumpAndSettle();

      expect(find.byType(ChatScreen), findsOneWidget);
    });

    testWidgets('a push in front is shown, and its tap opens the order', (
      tester,
    ) async {
      await launch(tester);
      const message = PushMessage(
        title: 'Price proposal',
        body: 'Digital Daily proposes 2 800 UAH.',
        channel: 'orders',
        kind: 'price_change_proposed',
        link: '/orders/$orderId',
      );

      service.receiveInFront(message);
      await tester.pumpAndSettle();
      expect(service.shown.single.showOn, PushChannel.orders);
      expect(find.byType(HomeShell), findsOneWidget);

      service.tapShown(message);
      await tester.pumpAndSettle();
      expect(find.byType(OrderDetailScreen), findsOneWidget);
    });

    testWidgets('a push without a link goes home, without crashing', (
      tester,
    ) async {
      await launch(tester);
      pending.open('/orders/$orderId');
      await tester.pumpAndSettle();

      service.tapInBackground(const PushMessage(kind: 'report_dismissed'));
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      expect(find.byType(OrderDetailScreen), findsNothing);
      expect(find.byType(HomeShell), findsOneWidget);
    });

    testWidgets('signed out, the tapped chat opens after sign-in', (
      tester,
    ) async {
      await launch(tester, signedIn: false);
      service.tapInBackground(
        const PushMessage(kind: 'chat_message', link: '/chats/$chatId'),
      );
      await tester.pumpAndSettle();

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

      expect(find.byType(ChatScreen), findsOneWidget);
      // Signing in registered the token and asked for the permission once.
      expect(
        requests.where((r) => r.method == 'PUT').single.url.path,
        '/api/v1/push-devices',
      );
      expect(service.prompts, 1);
    });
  });

  group('the chat on screen', () {
    const otherChatId = 'a0b1c2d3-e4f5-4a6b-8c7d-0e1f2a3b4c5d';
    const message = PushMessage(
      title: 'Digital Daily',
      body: 'The banner is ready.',
      channel: 'chats',
      tag: 'chat-$chatId',
      kind: 'chat_message',
      link: '/chats/$chatId',
    );

    /// The other side writes, and the backend sends the push.
    void arrive() {
      final thread = chats.threadData;
      chats.threadData = ChatThread(
        chat: thread.chat,
        messages: [
          ...thread.messages,
          sampleMessage(id: 'msg-3', text: 'The banner is ready.'),
        ],
      );
      service.receiveInFront(message);
    }

    Future<void> openChat(WidgetTester tester) async {
      await launch(tester);
      pending.open('/chats/$chatId');
      await tester.pumpAndSettle();
      expect(find.byType(ChatScreen), findsOneWidget);
      expect(find.text('The banner is ready.'), findsNothing);
    }

    testWidgets('gets the message instead of a notification', (tester) async {
      await openChat(tester);
      arrive();
      await tester.pumpAndSettle();

      expect(service.shown, isEmpty);
      expect(find.text('The banner is ready.'), findsOneWidget);
    });

    testWidgets('opened from the list, it does the same', (tester) async {
      chats.chatList = [sampleChat(id: chatId)];
      await launch(tester);
      await tester.tap(find.byIcon(Icons.chat_bubble_outline));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Digital Daily').last);
      await tester.pumpAndSettle();
      expect(find.byType(ChatScreen), findsOneWidget);

      arrive();
      await tester.pumpAndSettle();

      expect(service.shown, isEmpty);
      expect(find.text('The banner is ready.'), findsOneWidget);
    });

    testWidgets('a push for another chat is shown', (tester) async {
      await openChat(tester);
      final loads = chats.threadCalls;

      service.receiveInFront(
        const PushMessage(kind: 'chat_message', link: '/chats/$otherChatId'),
      );
      await tester.pumpAndSettle();

      expect(service.shown, hasLength(1));
      expect(chats.threadCalls, loads);
    });

    testWidgets('an order push is shown over it', (tester) async {
      await openChat(tester);
      service.receiveInFront(
        const PushMessage(
          kind: 'price_change_proposed',
          link: '/orders/$orderId',
        ),
      );
      await tester.pumpAndSettle();

      expect(service.shown, hasLength(1));
    });

    testWidgets('left, its pushes are shown again', (tester) async {
      await openChat(tester);
      await tester.tap(find.byTooltip('Home'));
      await tester.pumpAndSettle();
      expect(find.byType(ChatScreen), findsNothing);

      arrive();
      await tester.pumpAndSettle();
      expect(service.shown, hasLength(1));
    });

    testWidgets('covered by another screen, its pushes are shown', (
      tester,
    ) async {
      await openChat(tester);
      unawaited(
        Navigator.of(tester.element(find.byType(ChatScreen))).push(
          MaterialPageRoute<void>(builder: (_) => const Text('Attachment')),
        ),
      );
      await tester.pumpAndSettle();

      arrive();
      await tester.pumpAndSettle();
      expect(service.shown, hasLength(1));
    });

    testWidgets('while Adify is not in front, its pushes are shown', (
      tester,
    ) async {
      await openChat(tester);
      final loads = chats.threadCalls;
      addTearDown(
        () => tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.resumed,
        ),
      );
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);

      arrive();
      await tester.pump();
      await tester.pump();

      expect(service.shown, hasLength(1));
      // Loading it would mark a message as read that nobody has seen.
      expect(chats.threadCalls, loads);
    });

    /// A message that Android announced itself, without telling Adify.
    void addMessage() {
      final thread = chats.threadData;
      chats.threadData = ChatThread(
        chat: thread.chat,
        messages: [
          ...thread.messages,
          sampleMessage(
            id: 'msg-3',
            text: 'The banner is ready.',
            unread: true,
          ),
        ],
      );
    }

    Future<void> openChatFromList(WidgetTester tester) async {
      chats.chatList = [sampleChat(id: chatId)];
      await launch(tester);
      await tester.tap(find.byIcon(Icons.chat_bubble_outline));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Digital Daily').last);
      await tester.pumpAndSettle();
      expect(find.byType(ChatScreen), findsOneWidget);
    }

    Future<void> typeDraft(WidgetTester tester) async {
      await tester.enterText(
        find.byKey(const ValueKey('chat-input')),
        'Half a reply',
      );
      await tester.pump();
    }

    for (final (name, open) in [
      ('a link', openChat),
      ('the list', openChatFromList),
    ]) {
      testWidgets('opened from $name and left in the background, a tapped push '
          'shows the message and keeps the draft', (tester) async {
        await open(tester);
        await typeDraft(tester);
        final screen = tester.state(find.byType(ChatScreen));
        leaveApp(tester);
        addMessage();

        // Android delivers the tap before it brings Adify to the front.
        service.tapInBackground(message);
        await tester.pump();
        returnToApp(tester);
        await tester.pumpAndSettle();

        expect(find.text('The banner is ready.'), findsOneWidget);
        expect(find.text('Half a reply'), findsOneWidget);
        expect(tester.state(find.byType(ChatScreen)), same(screen));
        expect(chats.markedRead.last, contains('msg-3'));
      });

      testWidgets('opened from $name and in front, tapping an older '
          'notification loads it and keeps the draft', (tester) async {
        await open(tester);
        await typeDraft(tester);
        final screen = tester.state(find.byType(ChatScreen));
        addMessage();

        service.tapShown(message);
        await tester.pumpAndSettle();

        expect(find.text('The banner is ready.'), findsOneWidget);
        expect(find.text('Half a reply'), findsOneWidget);
        expect(tester.state(find.byType(ChatScreen)), same(screen));
      });
    }

    testWidgets('coming back without a tap loads it too', (tester) async {
      await openChat(tester);
      leaveApp(tester);
      addMessage();
      final loads = chats.threadCalls;
      returnToApp(tester);
      await tester.pumpAndSettle();

      expect(chats.threadCalls, loads + 1);
      expect(find.text('The banner is ready.'), findsOneWidget);
    });

    testWidgets('coming back with nothing new keeps the place in the chat', (
      tester,
    ) async {
      final thread = chats.threadData;
      chats.threadData = ChatThread(
        chat: thread.chat,
        messages: [
          for (var i = 0; i < 60; i++)
            sampleMessage(id: 'old-$i', text: 'Message $i'),
        ],
      );
      await openChat(tester);
      final scroll = tester
          .stateList<ScrollableState>(
            find.descendant(
              of: find.byType(ChatScreen),
              matching: find.byType(Scrollable),
            ),
          )
          .firstWhere((s) => s.position.maxScrollExtent > 500);
      scroll.position.jumpTo(300);
      await tester.pumpAndSettle();

      leaveApp(tester);
      returnToApp(tester);
      await tester.pumpAndSettle();

      expect(scroll.position.pixels, 300);
    });

    testWidgets('covered, it catches up only once it is visible', (
      tester,
    ) async {
      await openChat(tester);
      final navigator = Navigator.of(tester.element(find.byType(ChatScreen)));
      unawaited(
        navigator.push(
          MaterialPageRoute<void>(builder: (_) => const Text('Attachment')),
        ),
      );
      await tester.pumpAndSettle();
      final loads = chats.threadCalls;
      final reads = chats.markedRead.length;

      leaveApp(tester);
      addMessage();
      returnToApp(tester);
      await tester.pumpAndSettle();
      expect(chats.threadCalls, loads);
      expect(chats.markedRead, hasLength(reads));

      navigator.pop();
      await tester.pumpAndSettle();
      expect(chats.threadCalls, loads + 1);
      expect(find.text('The banner is ready.'), findsOneWidget);
    });

    for (final (name, open) in [
      ('a link', openChat),
      ('the list', openChatFromList),
    ]) {
      testWidgets('opened from $name and covered by an attachment, a tapped '
          'push shows the message and keeps the draft', (tester) async {
        await open(tester);
        await typeDraft(tester);
        final screen = tester.state(find.byType(ChatScreen));
        unawaited(
          Navigator.of(tester.element(find.byType(ChatScreen))).push(
            MaterialPageRoute<void>(builder: (_) => const Text('Attachment')),
          ),
        );
        await tester.pumpAndSettle();
        leaveApp(tester);
        addMessage();

        service.tapInBackground(message);
        await tester.pump();
        returnToApp(tester);
        await tester.pumpAndSettle();

        expect(find.text('Attachment'), findsNothing);
        expect(find.text('The banner is ready.'), findsOneWidget);
        expect(find.text('Half a reply'), findsOneWidget);
        expect(tester.state(find.byType(ChatScreen)), same(screen));
      });
    }

    testWidgets('a push while it is covered loads once it is visible', (
      tester,
    ) async {
      await openChat(tester);
      final navigator = Navigator.of(tester.element(find.byType(ChatScreen)));
      unawaited(
        navigator.push(
          MaterialPageRoute<void>(builder: (_) => const Text('Attachment')),
        ),
      );
      await tester.pumpAndSettle();
      arrive();
      await tester.pumpAndSettle();
      expect(service.shown, hasLength(1));

      navigator.pop();
      await tester.pumpAndSettle();
      expect(find.text('The banner is ready.'), findsOneWidget);
    });

    testWidgets('uncovered with nothing missed, it does not reload', (
      tester,
    ) async {
      await openChat(tester);
      final navigator = Navigator.of(tester.element(find.byType(ChatScreen)));
      final loads = chats.threadCalls;
      unawaited(
        navigator.push(
          MaterialPageRoute<void>(builder: (_) => const Text('Attachment')),
        ),
      );
      await tester.pumpAndSettle();
      navigator.pop();
      await tester.pumpAndSettle();

      expect(chats.threadCalls, loads);
    });

    testWidgets('a tapped push for another chat replaces it', (tester) async {
      await openChat(tester);

      service.tapInBackground(
        const PushMessage(kind: 'chat_message', link: '/chats/$otherChatId'),
      );
      await tester.pumpAndSettle();

      expect(chats.threadIds.last, otherChatId);
      expect(
        tester.widget<ChatScreen>(find.byType(ChatScreen)).chatId,
        otherChatId,
      );
    });
  });

  group('the order on screen', () {
    const message = PushMessage(
      title: 'Order completed',
      channel: 'orders',
      kind: 'order_completed',
      link: '/orders/$orderId',
    );

    /// The other side completes the order.
    void complete() => orders.orderList = [
      sampleOrder(
        id: orderId,
        listingTitle: 'Disputed banner',
        status: OrderStatus.done,
      ),
    ];

    OrderStatus shownStatus(WidgetTester tester) => tester
        .widget<OrderStatusBadge>(
          find.descendant(
            of: find.byType(OrderDetailScreen, skipOffstage: false),
            matching: find.byType(OrderStatusBadge, skipOffstage: false),
            skipOffstage: false,
          ),
        )
        .status;

    Future<void> openFromLink(WidgetTester tester) async {
      await launch(tester);
      pending.open('/orders/$orderId');
      await tester.pumpAndSettle();
      expect(shownStatus(tester), OrderStatus.inProgress);
    }

    Future<void> openFromList(WidgetTester tester) async {
      await launch(tester);
      await tester.tap(find.byIcon(Icons.receipt_long_outlined));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Disputed banner').last);
      await tester.pumpAndSettle();
      expect(shownStatus(tester), OrderStatus.inProgress);
    }

    for (final (name, open) in [
      ('a link', openFromLink),
      ('the list', openFromList),
    ]) {
      testWidgets('opened from $name and left in the background, a tapped '
          'push shows the new state', (tester) async {
        await open(tester);
        final screen = tester.state(find.byType(OrderDetailScreen));
        leaveApp(tester);
        complete();

        service.tapInBackground(message);
        await tester.pump();
        returnToApp(tester);
        await tester.pumpAndSettle();

        expect(shownStatus(tester), OrderStatus.done);
        expect(tester.state(find.byType(OrderDetailScreen)), same(screen));
      });

      testWidgets('opened from $name, a push in front updates it and is still '
          'shown; its tap keeps the screen', (tester) async {
        await open(tester);
        final screen = tester.state(find.byType(OrderDetailScreen));
        complete();

        service.receiveInFront(message);
        await tester.pumpAndSettle();
        expect(service.shown, hasLength(1));
        expect(shownStatus(tester), OrderStatus.done);

        final loads = orders.detailCalls;
        service.tapShown(message);
        await tester.pumpAndSettle();
        expect(orders.detailCalls, loads + 1);
        expect(tester.state(find.byType(OrderDetailScreen)), same(screen));
      });
    }

    testWidgets('coming back without a tap updates it', (tester) async {
      await openFromLink(tester);
      leaveApp(tester);
      complete();
      returnToApp(tester);
      await tester.pumpAndSettle();

      expect(shownStatus(tester), OrderStatus.done);
    });

    testWidgets('covered by its chat, it updates once the chat closes', (
      tester,
    ) async {
      await openFromLink(tester);
      final loads = orders.detailCalls;
      final openChat = find.text('Open chat');
      await tester.ensureVisible(openChat);
      await tester.pumpAndSettle();
      await tester.tap(openChat);
      await tester.pumpAndSettle();
      expect(find.byType(ChatScreen), findsOneWidget);

      complete();
      service.receiveInFront(message);
      await tester.pumpAndSettle();
      expect(service.shown, hasLength(1));
      expect(orders.detailCalls, loads);

      Navigator.of(tester.element(find.byType(ChatScreen))).pop();
      await tester.pumpAndSettle();
      expect(orders.detailCalls, loads + 1);
      expect(shownStatus(tester), OrderStatus.done);
    });

    testWidgets('a push for another order does not reload it', (tester) async {
      await openFromLink(tester);
      final loads = orders.detailCalls;
      service.receiveInFront(
        const PushMessage(
          kind: 'order_completed',
          link: '/orders/b0b1c2d3-e4f5-4a6b-8c7d-0e1f2a3b4c5d',
        ),
      );
      await tester.pumpAndSettle();

      expect(service.shown, hasLength(1));
      expect(orders.detailCalls, loads);
    });
  });

  testWidgets('a tapped push for another order replaces the open one', (
    tester,
  ) async {
    const otherOrderId = 'b0b1c2d3-e4f5-4a6b-8c7d-0e1f2a3b4c5d';
    orders.orderList.add(
      sampleOrder(id: otherOrderId, listingTitle: 'Second order'),
    );
    await launch(tester);
    pending.open('/orders/$orderId');
    await tester.pumpAndSettle();

    service.tapInBackground(
      const PushMessage(kind: 'dispute_opened', link: '/orders/$otherOrderId'),
    );
    await tester.pumpAndSettle();

    expect(orders.lastId, otherOrderId);
    expect(find.text('Second order'), findsWidgets);
  });

  group('permission denied', () {
    testWidgets('the app stays usable and Profile explains how to turn it on', (
      tester,
    ) async {
      service = FakePushService(enabled: false, grant: false);
      await launch(tester, signedIn: false);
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
      expect(service.prompts, 1);

      // Browsing, chats, and orders work as before.
      expect(find.byType(ListingsScreen), findsOneWidget);
      pending.open('/orders/$orderId');
      await tester.pumpAndSettle();
      expect(find.byType(OrderDetailScreen), findsOneWidget);
      await tester.tap(find.byTooltip('Home'));
      await tester.pumpAndSettle();

      await openProfile(tester);
      expect(tester.widget<Text>(status()).data, 'Off');
      expect(
        tester.widget<Text>(hint()).data,
        contains('Chats and orders keep working without notifications'),
      );

      await tester.tap(
        find.byKey(const ValueKey('notifications-open-settings')),
      );
      await tester.pumpAndSettle();
      expect(service.settingsOpened, 1);

      // Allowed in settings, back in Adify.
      service.enabled = true;
      await push.resume();
      await tester.pumpAndSettle();
      expect(tester.widget<Text>(status()).data, 'On');
    });

    testWidgets('Android 9–12 with notifications off in settings', (
      tester,
    ) async {
      // No runtime prompt there: "asking" only reports the setting.
      service = FakePushService(enabled: false, grant: false);
      await launch(tester);
      await openProfile(tester);

      expect(tester.widget<Text>(status()).data, 'Off');
      expect(hint(), findsOneWidget);
      expect(
        find.byKey(const ValueKey('notifications-open-settings')),
        findsOneWidget,
      );
    });
  });

  testWidgets('a build without Firebase says push is not available', (
    tester,
  ) async {
    await launch(tester, pushService: const DisabledPushService());
    await openProfile(tester);

    expect(tester.widget<Text>(status()).data, 'Not available in this build');
    expect(hint(), findsOneWidget);
    expect(
      find.byKey(const ValueKey('notifications-open-settings')),
      findsNothing,
    );
    expect(requests.where((r) => r.url.path.contains('push-devices')), isEmpty);
  });

  testWidgets('sign-out from Profile removes the token first', (tester) async {
    await launch(tester);
    await openProfile(tester);

    await tester.ensureVisible(find.text('Sign out'));
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();

    final calls = [for (final r in requests) '${r.method} ${r.url.path}'];
    final delete = calls.indexOf('DELETE /api/v1/push-devices/fcm-token-1');
    expect(delete, isNonNegative);
    expect(calls.indexOf('POST /api/v1/auth/sign-out'), greaterThan(delete));
    expect(auth.status, AuthStatus.signedOut);
  });
}
