import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/format.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/orders/order_detail_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

void main() {
  Widget harness(
    FakeOrdersRepository repository, {
    String? id,
    ValueChanged<String>? onOpenChat,
  }) => MaterialApp(
    theme: AppTheme.light(),
    home: OrderDetailScreen(
      orderId: id ?? sampleOrder().id,
      repository: repository,
      onOpenChat: onOpenChat,
    ),
  );

  Future<void> pumpTall(WidgetTester tester, Widget widget) async {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(widget);
    await tester.pumpAndSettle();
  }

  testWidgets('renders terms, parties, timeline, and stages', (tester) async {
    final order = sampleOrder();
    await pumpTall(tester, harness(FakeOrdersRepository()));

    expect(find.text('In progress'), findsOneWidget);
    expect(find.text('Your listing'), findsOneWidget);
    expect(find.text('Banner on a technology blog'), findsOneWidget);
    expect(
      find.text('A 728x90 banner above the fold for one month.'),
      findsOneWidget,
    );
    expect(find.text('2,500 UAH'), findsOneWidget);
    expect(find.text('Olena Marchenko'), findsOneWidget);
    expect(find.text('Customer'), findsOneWidget);
    expect(find.text('Digital Daily'), findsOneWidget);
    expect(find.text('Provider'), findsOneWidget);
    expect(find.text('Deadline'), findsWidgets);
    expect(find.text('20 December 2026'), findsOneWidget);
    expect(find.text(formatDay(order.createdAt.toLocal())), findsWidgets);
    expect(find.text('1 of 2 completed'), findsOneWidget);
    expect(find.text('Design mockup'), findsOneWidget);
    expect(find.text('Publish the banner'), findsOneWidget);
    expect(find.text('Deadline 10 December 2026'), findsOneWidget);
    expect(
      find.text(
        'Completed ${formatDay(order.stages.first.completedAt!.toLocal())}',
      ),
      findsOneWidget,
    );
    expect(find.byIcon(Icons.check_circle), findsOneWidget);
    expect(find.byIcon(Icons.radio_button_unchecked), findsOneWidget);
  });

  testWidgets('explains when no stages were agreed', (tester) async {
    final repository = FakeOrdersRepository(
      orderList: [sampleOrder(stages: const [])],
    );
    await pumpTall(tester, harness(repository));

    expect(find.text('No stages were agreed for this order.'), findsOneWidget);
  });

  testWidgets('shows the amount due while payment is awaited', (tester) async {
    final repository = FakeOrdersRepository(
      orderList: [
        sampleOrder(status: OrderStatus.awaitingPayment, amountDueUah: 1500.5),
      ],
    );
    await pumpTall(tester, harness(repository));

    expect(find.text('Awaiting payment'), findsOneWidget);
    expect(find.text('Due now'), findsOneWidget);
    expect(find.text('1,500.50 UAH'), findsOneWidget);
  });

  testWidgets('opens the chat the order was created in', (tester) async {
    String? opened;
    await pumpTall(
      tester,
      harness(FakeOrdersRepository(), onOpenChat: (id) => opened = id),
    );

    await tester.scrollUntilVisible(
      find.byKey(const ValueKey('open-order-chat')),
      300,
    );
    await tester.tap(find.byKey(const ValueKey('open-order-chat')));
    await tester.pump();

    expect(opened, 'chat-1');
  });

  testWidgets('hides Open chat when there is no chat or callback', (
    tester,
  ) async {
    await pumpTall(
      tester,
      harness(
        FakeOrdersRepository(orderList: [sampleOrder(chatId: null)]),
        onOpenChat: (_) {},
      ),
    );

    expect(find.byKey(const ValueKey('open-order-chat')), findsNothing);
  });

  testWidgets('shows a not-available state and retries after an error', (
    tester,
  ) async {
    final repository = FakeOrdersRepository(
      error: const ApiException(message: 'Cannot reach the Adify server.'),
    );
    await pumpTall(tester, harness(repository));

    expect(find.text('This order is not available'), findsOneWidget);

    repository.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Banner on a technology blog'), findsOneWidget);
  });
}
