import 'dart:async';

import 'package:adify_mobile/app.dart';
import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/device/device_files.dart';
import 'package:adify_mobile/core/device/incoming_share.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/theme/theme_controller.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

/// ADY-061-T2, T3, and T4 through the real app and router: sharing into Adify,
/// choosing an order, and the failure states.
void main() {
  const attach = ValueKey('share-attach');

  late FakeOrdersRepository orders;
  late FakeDeviceFiles device;

  setUp(() {
    orders = FakeOrdersRepository(
      orderList: [
        sampleOrder(id: 'working', listingTitle: 'Order being worked on'),
        sampleOrder(
          id: 'paid',
          status: OrderStatus.paid,
          listingTitle: 'Paid order',
          creativeUploadAllowed: true,
        ),
        sampleOrder(
          id: 'done',
          status: OrderStatus.done,
          listingTitle: 'Finished order',
        ),
      ],
    );
    device = FakeDeviceFiles();
  });

  /// Starts the app as `main.dart` does. A signed-out user can then sign in
  /// with any credentials.
  Future<void> launch(
    WidgetTester tester, {
    bool signedIn = true,
    Size size = const Size(800, 1600),
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((_) async => http.Response(tokensJson(), 200)),
    );
    final auth = AuthController(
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
        chats: FakeChatsRepository(),
        orders: orders,
        device: device,
        incoming: incoming,
      ),
    );
    unawaited(auth.restoreSession());
    unawaited(incoming.receive());
    await tester.pumpAndSettle();
  }

  Future<void> choose(WidgetTester tester, String orderId) async {
    await tester.tap(find.byKey(ValueKey('share-order-$orderId')));
    await tester.pump();
    await tester.tap(find.byKey(attach));
  }

  FilledButton attachButton(WidgetTester tester) =>
      tester.widget<FilledButton>(find.byKey(attach));

  testWidgets('a share that starts the app is attached as evidence', (
    tester,
  ) async {
    device.shared = SharedContent(files: [sampleDeviceFile()]);
    await launch(tester);

    expect(find.text('Attach to an order'), findsOneWidget);
    expect(find.text('screenshot.png'), findsOneWidget);
    expect(find.text('Order being worked on'), findsOneWidget);
    expect(find.text('Paid order'), findsNothing);
    expect(find.text('Finished order'), findsNothing);
    expect(attachButton(tester).onPressed, isNull);

    await choose(tester, 'working');
    await tester.pumpAndSettle();

    expect(orders.sentEvidence.single.orderId, 'working');
    expect(orders.sentEvidence.single.files, ['screenshot.png']);
    expect(orders.lastId, 'working');
    expect(find.text('Evidence attached.'), findsOneWidget);
    expect(find.text('Attach to an order'), findsNothing);

    // The order is the only screen now, so it offers a way to the rest.
    await tester.tap(find.byTooltip('Home'));
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsOneWidget);
  });

  testWidgets('a share into the running app opens on top; Cancel drops it', (
    tester,
  ) async {
    await launch(tester);
    expect(find.byType(NavigationBar), findsOneWidget);

    device.share(const SharedContent(text: 'https://example.com/post'));
    await tester.pumpAndSettle();
    expect(find.text('https://example.com/post'), findsOneWidget);

    await tester.tap(find.byTooltip('Cancel'));
    await tester.pumpAndSettle();

    expect(find.byType(NavigationBar), findsOneWidget);
    expect(orders.sentEvidence, isEmpty);
  });

  testWidgets('a signed-out user signs in and returns to the share', (
    tester,
  ) async {
    device.shared = SharedContent(files: [sampleDeviceFile()]);
    await launch(tester, signedIn: false);
    expect(
      find.text('Sign in to attach what you shared to an order.'),
      findsOneWidget,
    );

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

    expect(find.text('Attach to an order'), findsOneWidget);
    expect(find.text('screenshot.png'), findsOneWidget);
  });

  testWidgets('no eligible orders is explained for both purposes', (
    tester,
  ) async {
    orders.orderList = [sampleOrder(status: OrderStatus.done)];
    device.shared = SharedContent(files: [sampleDeviceFile()]);
    await launch(tester);

    expect(
      find.textContaining('no orders that accept evidence'),
      findsOneWidget,
    );
    await tester.tap(find.text('Creative'));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('no orders that accept a creative'),
      findsOneWidget,
    );
    expect(attachButton(tester).onPressed, isNull);
  });

  testWidgets('a failed upload keeps the file and can be repeated', (
    tester,
  ) async {
    orders.uploadError = const ApiException(
      message: 'Cannot reach the Adify server. Check your connection.',
    );
    device.shared = SharedContent(files: [sampleDeviceFile()]);
    await launch(tester);

    await choose(tester, 'working');
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Cannot reach the Adify server'),
      findsOneWidget,
    );
    expect(find.text('screenshot.png'), findsOneWidget);

    orders.uploadError = null;
    await tester.tap(find.byKey(attach));
    await tester.pumpAndSettle();
    expect(find.text('Evidence attached.'), findsOneWidget);
  });

  testWidgets('orders that cannot be loaded can be loaded again', (
    tester,
  ) async {
    orders.error = const ApiException(message: 'Cannot reach the server.');
    device.shared = SharedContent(files: [sampleDeviceFile()]);
    await launch(tester);
    expect(find.text('Cannot reach the server.'), findsOneWidget);

    orders.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Order being worked on'), findsOneWidget);
  });

  testWidgets('a creative goes through the validation of ADY-055', (
    tester,
  ) async {
    orders.creativeAnswer = const CreativeUpload(
      accepted: false,
      report: [
        CreativeCheck(
          label: 'Malware scan',
          passed: true,
          actual: 'clean',
          allowed: 'clean',
        ),
        CreativeCheck(
          label: 'Dimensions',
          passed: false,
          actual: '100 × 100 px',
          allowed: '728 × 90 px',
        ),
      ],
    );
    device.shared = SharedContent(files: [sampleDeviceFile('banner.png')]);
    await launch(tester);
    await tester.tap(find.text('Creative'));
    await tester.pumpAndSettle();
    expect(find.text('Order being worked on'), findsNothing);

    await choose(tester, 'paid');
    await tester.pumpAndSettle();
    expect(find.textContaining('did not pass the checks'), findsOneWidget);
    expect(find.text('100 × 100 px; allowed: 728 × 90 px'), findsOneWidget);
    expect(find.text('Attach to an order'), findsOneWidget);

    orders.creativeAnswer = const CreativeUpload(accepted: true, report: []);
    await tester.tap(find.byKey(attach));
    await tester.pumpAndSettle();

    expect(orders.sentCreatives.last.orderId, 'paid');
    expect(orders.sentCreatives.last.file, 'banner.png');
    expect(orders.sentEvidence, isEmpty);
    expect(find.text('Creative checked and attached.'), findsOneWidget);
  });

  testWidgets('a creative is one file; the others can be removed', (
    tester,
  ) async {
    device.shared = SharedContent(
      files: [sampleDeviceFile('a.png'), sampleDeviceFile('b.png')],
    );
    await launch(tester);
    await tester.tap(find.text('Creative'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('share-order-paid')));
    await tester.pump();
    expect(find.textContaining('A creative is one file'), findsOneWidget);
    expect(attachButton(tester).onPressed, isNull);

    await tester.tap(find.byTooltip('Remove a.png'));
    await tester.pump();
    await tester.tap(find.byKey(attach));
    await tester.pumpAndSettle();

    expect(orders.sentCreatives.single.file, 'b.png');
  });

  testWidgets('a second share replaces the one being sent', (tester) async {
    orders.uploadGate = Completer<void>();
    device.shared = SharedContent(files: [sampleDeviceFile('first.png')]);
    await launch(tester);
    await choose(tester, 'working');
    await tester.pump();
    expect(find.text('Uploading and scanning…'), findsOneWidget);

    device.share(SharedContent(files: [sampleDeviceFile('second.png')]));
    await tester.pumpAndSettle();
    orders.uploadGate!.complete();
    await tester.pumpAndSettle();

    expect(find.text('second.png'), findsOneWidget);
    expect(find.text('first.png'), findsNothing);
    expect(find.text('Attach to an order'), findsOneWidget);
  });

  for (final size in const [Size(360, 640), Size(640, 360), Size(320, 480)]) {
    testWidgets('a rejected creative fits $size', (tester) async {
      orders.creativeAnswer = CreativeUpload(
        accepted: false,
        report: [
          for (var i = 0; i < 8; i++)
            CreativeCheck(
              label: 'Check $i',
              passed: i.isEven,
              actual: '100 × 100 px',
              allowed: '728 × 90 px',
            ),
        ],
      );
      device.shared = SharedContent(files: [sampleDeviceFile()]);
      await launch(tester, size: size);
      await tester.ensureVisible(find.text('Creative'));
      await tester.tap(find.text('Creative'));
      await tester.pumpAndSettle();
      final order = find.byKey(const ValueKey('share-order-paid'));
      await tester.scrollUntilVisible(
        order,
        100,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.pumpAndSettle();
      await choose(tester, 'paid');
      await tester.pumpAndSettle();

      expect(find.textContaining('did not pass the checks'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('a share that could not be read says so', (tester) async {
    device.shared = const SharedContent(skipped: 1);
    await launch(tester);

    expect(find.text('Nothing to attach'), findsOneWidget);
    await tester.tap(find.text('Close'));
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsOneWidget);
  });
}
