import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/orders/orders_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

void main() {
  Widget harness(
    FakeOrdersRepository repository, {
    ValueChanged<String>? onOpen,
  }) => MaterialApp(
    theme: AppTheme.light(),
    home: OrdersScreen(repository: repository, onOpenOrder: onOpen ?? (_) {}),
  );

  testWidgets('lists orders with status, price, details, and deadline', (
    tester,
  ) async {
    await tester.pumpWidget(harness(FakeOrdersRepository()));
    await tester.pumpAndSettle();

    expect(find.text('In progress'), findsOneWidget);
    expect(find.text('Banner on a technology blog'), findsOneWidget);
    expect(find.text('2,500 UAH'), findsOneWidget);
    expect(find.text('Deadline 20 December 2026'), findsOneWidget);
    expect(
      find.text('A 728x90 banner above the fold for one month.'),
      findsOneWidget,
    );
  });

  testWidgets('shows no deadline and other states', (tester) async {
    final repository = FakeOrdersRepository(
      orderList: [
        sampleOrder(
          id: 'order-2',
          status: OrderStatus.awaitingPayment,
          noDeadline: true,
          price: 900,
          details: 'Monthly banner placement.',
        ),
      ],
    );

    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    expect(find.text('Awaiting payment'), findsOneWidget);
    expect(find.text('No deadline'), findsOneWidget);
    expect(find.text('900 UAH'), findsOneWidget);
  });

  testWidgets('opens the tapped order', (tester) async {
    String? opened;
    await tester.pumpWidget(
      harness(FakeOrdersRepository(), onOpen: (id) => opened = id),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Banner on a technology blog'));
    await tester.pump();

    expect(opened, 'order-1');
  });

  testWidgets('shows the empty state', (tester) async {
    await tester.pumpWidget(harness(FakeOrdersRepository(orderList: [])));
    await tester.pumpAndSettle();

    expect(find.text('No orders yet'), findsOneWidget);
  });

  testWidgets('shows an error and retries', (tester) async {
    final repository = FakeOrdersRepository(
      error: const ApiException(message: 'Cannot reach the Adify server.'),
    );
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    expect(find.text('Your orders could not be loaded'), findsOneWidget);

    repository.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('In progress'), findsOneWidget);
  });
}
