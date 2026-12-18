import 'package:adify_mobile/app.dart';
import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/device/incoming_share.dart';
import 'package:adify_mobile/core/format.dart';
import 'package:adify_mobile/core/offline/offline_cache.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

/// The airplane-mode acceptance of ADY-062, through the real router.
void main() {
  const noConnection = ApiException.noConnection();
  final savedAt = DateTime.now().subtract(const Duration(days: 2));
  final lastUpdated = 'Last updated ${formatUpdated(savedAt)}';
  final banner = find.byKey(const ValueKey('offline-banner'));
  final input = find.byKey(const ValueKey('chat-input'));
  final send = find.byKey(const ValueKey('chat-send'));

  late FakeConnection connection;
  late FakeChatsRepository chats;
  late FakeOrdersRepository orders;

  setUp(() {
    connection = FakeConnection();
    chats = FakeChatsRepository();
    orders = FakeOrdersRepository();
  });

  void airplaneMode() {
    chats
      ..error = noConnection
      ..savedChatList = Saved([sampleChat()], savedAt)
      ..savedThreadData = Saved(chats.threadData, savedAt)
      ..savedUnread = const UnreadSummary(count: 1, byChat: {'chat-1': 1});
    orders
      ..error = noConnection
      ..savedOrderList = Saved([sampleOrder()], savedAt);
    connection.goOffline();
  }

  void networkBack() {
    chats.error = null;
    orders.error = null;
    connection.networkUp = true;
  }

  Future<void> launch(WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((_) async => http.Response(tokensJson(), 200)),
    );
    final device = FakeDeviceFiles();
    final auth = AuthController(
      AuthRepository(api: api, tokens: MemoryTokenStore('refresh-1')),
    );
    await tester.pumpWidget(
      AdifyApp(
        api: api,
        auth: auth,
        theme: ThemeController(MemoryThemeStore()),
        connection: connection.monitor,
        listings: FakeListingsRepository(),
        chats: chats,
        orders: orders,
        device: device,
        incoming: IncomingShare(device),
      ),
    );
    await auth.restoreSession();
    await tester.pumpAndSettle();
  }

  Future<void> openTab(WidgetTester tester, String label) async {
    await tester.tap(
      find.descendant(
        of: find.byType(NavigationBar),
        matching: find.text(label),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('online screens show no offline banner', (tester) async {
    await launch(tester);
    await openTab(tester, 'Chats');

    expect(find.text('Digital Daily'), findsOneWidget);
    expect(banner, findsNothing);
    expect(chats.saveThreadsCalls, 1);
  });

  testWidgets('saved chats open offline and say how old they are', (
    tester,
  ) async {
    airplaneMode();
    await launch(tester);
    await openTab(tester, 'Chats');

    expect(find.text('Offline, read-only'), findsOneWidget);
    expect(find.text(lastUpdated), findsOneWidget);
    expect(find.byKey(const ValueKey('chat-unread-badge')), findsOneWidget);

    await tester.tap(find.text('Digital Daily'));
    await tester.pumpAndSettle();

    expect(find.text('Hello there'), findsOneWidget);
    expect(find.text(lastUpdated), findsOneWidget);
    expect(chats.threadCalls, 0);
    expect(chats.markedRead, isEmpty);
  });

  testWidgets('saved active orders open offline', (tester) async {
    airplaneMode();
    await launch(tester);
    await openTab(tester, 'Orders');

    expect(find.text(lastUpdated), findsOneWidget);
    expect(
      find.text('Only active orders are kept on this device.'),
      findsOneWidget,
    );

    await tester.tap(find.text('Banner on a technology blog').last);
    await tester.pumpAndSettle();

    expect(find.text('Design mockup'), findsOneWidget);
    expect(find.text(lastUpdated), findsOneWidget);
    expect(orders.detailCalls, 0);
  });

  testWidgets('a message offline shows "No connection" and stays', (
    tester,
  ) async {
    airplaneMode();
    await launch(tester);
    await openTab(tester, 'Chats');
    await tester.tap(find.text('Digital Daily'));
    await tester.pumpAndSettle();

    await tester.enterText(input, 'Are you there?');
    await tester.pump();
    await tester.tap(send);
    await tester.pumpAndSettle();

    expect(find.textContaining('No connection'), findsOneWidget);
    expect(chats.sentTexts, isEmpty);
    expect(tester.widget<TextField>(input).controller!.text, 'Are you there?');

    networkBack();
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.textContaining('No connection'), findsNothing);

    await tester.tap(send);
    await tester.pumpAndSettle();
    expect(chats.sentTexts, ['Are you there?']);
  });

  testWidgets('the message that finds the network gone says the same', (
    tester,
  ) async {
    chats.sendError = noConnection;
    await launch(tester);
    await openTab(tester, 'Chats');
    await tester.tap(find.text('Digital Daily'));
    await tester.pumpAndSettle();

    await tester.enterText(input, 'Are you there?');
    await tester.pump();
    await tester.tap(send);
    await tester.pumpAndSettle();

    expect(find.textContaining('No connection'), findsOneWidget);
  });

  testWidgets('files cannot be added or opened offline', (tester) async {
    chats.threadData = ChatThread(
      chat: sampleChat(),
      messages: [
        sampleMessage(attachments: [sampleChatAttachment()]),
      ],
    );
    airplaneMode();
    await launch(tester);
    await openTab(tester, 'Chats');
    await tester.tap(find.text('Digital Daily'));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('chat-attach')));
    await tester.pumpAndSettle();
    expect(
      find.text('No connection. Attach files when you are online.'),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const ValueKey('attachment-att-1')));
    await tester.pump();
    expect(
      find.text('No connection. Files are not kept on this device.'),
      findsOneWidget,
    );
    expect(chats.fetchedAttachments, isEmpty);
  });

  testWidgets('everything syncs by itself when the network is back', (
    tester,
  ) async {
    airplaneMode();
    await launch(tester);
    await openTab(tester, 'Chats');
    await tester.tap(find.text('Digital Daily'));
    await tester.pumpAndSettle();

    chats
      ..chatList = [sampleChat(counterpartName: 'New Daily')]
      ..threadData = ChatThread(
        chat: sampleChat(),
        messages: [sampleMessage(text: 'News', unread: true)],
      );
    orders.orderList = [sampleOrder(status: OrderStatus.inReview)];
    networkBack();
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();

    expect(find.text('News'), findsOneWidget);
    expect(banner, findsNothing);
    expect(chats.markedRead, [
      ['msg-1'],
    ]);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('New Daily'), findsOneWidget);
    await openTab(tester, 'Orders');
    expect(find.text('In review'), findsOneWidget);
    expect(banner, findsNothing);
  });

  testWidgets('a connection lost with a list open keeps it on screen', (
    tester,
  ) async {
    orders.orderList = [
      sampleOrder(),
      sampleOrder(id: 'order-2', status: OrderStatus.done),
    ];
    await launch(tester);
    await openTab(tester, 'Orders');

    airplaneMode();
    await tester.pumpAndSettle();

    expect(find.text('Done'), findsOneWidget);
    expect(find.text('Offline, read-only'), findsOneWidget);
    expect(find.textContaining('Last updated'), findsOneWidget);
    expect(orders.listCalls, 1);
  });

  testWidgets('a chat that was never saved says it cannot be loaded', (
    tester,
  ) async {
    airplaneMode();
    chats.savedThreadData = null;
    await launch(tester);
    await openTab(tester, 'Chats');
    await tester.tap(find.text('Digital Daily'));
    await tester.pumpAndSettle();

    expect(find.text('This chat could not be loaded'), findsOneWidget);
    expect(banner, findsNothing);
  });

  testWidgets('a server problem shows the copy with the reason', (
    tester,
  ) async {
    airplaneMode();
    networkBack();
    connection.monitor.report(reachable: true);
    orders.error = const ApiException(
      statusCode: 502,
      message: 'The Adify server had a problem. Try again later.',
    );
    await launch(tester);
    await openTab(tester, 'Orders');

    expect(
      find.text('The Adify server had a problem. Try again later.'),
      findsOneWidget,
    );
    expect(find.text(lastUpdated), findsOneWidget);
    expect(find.text('In progress'), findsOneWidget);
  });
}
