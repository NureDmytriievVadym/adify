import 'dart:async';

import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/device/device_files.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/orders/order_detail_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';
import '../support/lifecycle.dart';

/// ADY-061-T1 and T4: "Add evidence" > "Camera" and its failure states.
void main() {
  late FakeOrdersRepository orders;
  late FakeDeviceFiles device;

  setUp(() {
    orders = FakeOrdersRepository();
    device = FakeDeviceFiles()..photo = sampleDeviceFile('photo.jpg');
  });

  Future<void> pumpOrder(WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 2000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: OrderDetailScreen(
          orderId: 'order-1',
          repository: orders,
          device: device,
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  /// Does not settle at the end: a progress indicator never does.
  Future<void> takePhoto(WidgetTester tester) async {
    await tester.tap(find.byKey(const ValueKey('add-evidence')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('evidence-camera')));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
  }

  testWidgets('a photo is uploaded, scanned, and listed', (tester) async {
    orders.uploadGate = Completer<void>();
    await pumpOrder(tester);
    expect(find.text('No evidence has been added yet.'), findsOneWidget);

    await takePhoto(tester);
    expect(find.text('Uploading and scanning photo.jpg…'), findsOneWidget);
    expect(find.byKey(const ValueKey('add-evidence')), findsNothing);

    orders.uploadGate!.complete();
    await tester.pumpAndSettle();

    expect(orders.sentEvidence.single.orderId, 'order-1');
    expect(orders.sentEvidence.single.files, ['photo.jpg']);
    expect(find.text('photo.jpg · 2 KB'), findsOneWidget);
    expect(find.text('Evidence attached.'), findsOneWidget);
    expect(find.byKey(const ValueKey('add-evidence')), findsOneWidget);
  });

  testWidgets('leaving the camera without a photo changes nothing', (
    tester,
  ) async {
    device.photo = null;
    await pumpOrder(tester);

    await takePhoto(tester);

    expect(device.photosTaken, 1);
    expect(orders.sentEvidence, isEmpty);
    expect(find.byKey(const ValueKey('add-evidence')), findsOneWidget);
  });

  testWidgets('no network keeps the photo for another try', (tester) async {
    orders.uploadError = const ApiException(
      message: 'Cannot reach the Adify server. Check your connection.',
    );
    await pumpOrder(tester);
    await takePhoto(tester);
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Cannot reach the Adify server'),
      findsOneWidget,
    );

    orders.uploadError = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(device.photosTaken, 1);
    expect(orders.sentEvidence, hasLength(2));
    expect(find.text('photo.jpg · 2 KB'), findsOneWidget);
  });

  testWidgets('an infected photo can only be discarded', (tester) async {
    orders.uploadError = const ApiException(
      statusCode: 422,
      message: 'photo.jpg: rejected by the malware scan (Eicar).',
    );
    await pumpOrder(tester);
    await takePhoto(tester);
    await tester.pumpAndSettle();

    expect(find.textContaining('rejected by the malware scan'), findsOneWidget);
    expect(find.text('Try again'), findsNothing);

    await tester.tap(find.text('Discard photo'));
    await tester.pumpAndSettle();

    expect(find.textContaining('rejected by the malware scan'), findsNothing);
    expect(find.byKey(const ValueKey('add-evidence')), findsOneWidget);
  });

  testWidgets('a denied camera is explained and can be tried again', (
    tester,
  ) async {
    device.cameraProblem = CameraProblem.denied;
    await pumpOrder(tester);
    await takePhoto(tester);

    expect(find.textContaining('Adify needs the camera'), findsOneWidget);
    expect(find.text('Open settings'), findsNothing);

    device.cameraProblem = null;
    await takePhoto(tester);
    await tester.pumpAndSettle();

    expect(find.textContaining('Adify needs the camera'), findsNothing);
    expect(find.text('photo.jpg · 2 KB'), findsOneWidget);
  });

  testWidgets('a blocked camera leads to the app settings', (tester) async {
    device.cameraProblem = CameraProblem.blocked;
    await pumpOrder(tester);
    await takePhoto(tester);

    await tester.tap(find.text('Open settings'));

    expect(device.settingsOpened, 1);
  });

  for (final status in OrderStatus.values) {
    final accepts =
        status == OrderStatus.inProgress || status == OrderStatus.inReview;
    testWidgets('$status ${accepts ? 'offers' : 'hides'} Add evidence', (
      tester,
    ) async {
      orders.orderList = [sampleOrder(status: status)];
      await pumpOrder(tester);

      expect(
        find.byKey(const ValueKey('add-evidence')),
        accepts ? findsOneWidget : findsNothing,
      );
    });
  }

  testWidgets('an unsent photo survives leaving Adify and coming back', (
    tester,
  ) async {
    orders.uploadError = const ApiException.noConnection();
    await pumpOrder(tester);
    await takePhoto(tester);
    await tester.pumpAndSettle();
    expect(find.text('Discard photo'), findsOneWidget);
    final loads = orders.detailCalls;

    leaveApp(tester);
    returnToApp(tester);
    await tester.pumpAndSettle();
    expect(orders.detailCalls, loads + 1);
    expect(find.text('Discard photo'), findsOneWidget);

    orders.uploadError = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(orders.sentEvidence.last.files, ['photo.jpg']);
    expect(find.text('photo.jpg · 2 KB'), findsOneWidget);
  });

  testWidgets('an upload goes on while the order reloads', (tester) async {
    orders.uploadGate = Completer<void>();
    await pumpOrder(tester);
    await takePhoto(tester);
    final loads = orders.detailCalls;

    leaveApp(tester);
    returnToApp(tester);
    await tester.pump();
    await tester.pump();
    expect(orders.detailCalls, loads + 1);
    expect(find.text('Uploading and scanning photo.jpg…'), findsOneWidget);

    orders.uploadGate!.complete();
    await tester.pumpAndSettle();
    expect(orders.sentEvidence, hasLength(1));
    expect(find.text('photo.jpg · 2 KB'), findsOneWidget);
  });
}
