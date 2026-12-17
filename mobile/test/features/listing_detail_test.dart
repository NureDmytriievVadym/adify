import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/listings/listing_detail_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

void main() {
  Widget harness(FakeListingsRepository repository, {String? id}) =>
      MaterialApp(
        theme: AppTheme.light(),
        home: ListingDetailScreen(
          listingId: id ?? sampleListing().id,
          repository: repository,
        ),
      );

  testWidgets('renders the listing, owner, audience, and placement', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(harness(FakeListingsRepository()));
    await tester.pumpAndSettle();

    expect(find.text('Banner on a technology blog'), findsOneWidget);
    expect(find.text('2,500 UAH'), findsOneWidget);
    expect(find.text('Digital Daily'), findsOneWidget);
    expect(find.text('Provider'), findsOneWidget);
    expect(find.text('Digital banner'), findsOneWidget);
    expect(find.text('Dimensions'), findsOneWidget);
    expect(find.text('728 x 90 px'), findsOneWidget);
    expect(find.text('Age 18–34'), findsOneWidget);
    expect(find.text('Ukraine'), findsOneWidget);
    expect(find.text('tech-savvy'), findsOneWidget);
    expect(
      find.text(
        'A 728x90 banner above the fold on a technology blog for one month.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('shows a not-available message for an unknown id', (
    tester,
  ) async {
    await tester.pumpWidget(harness(FakeListingsRepository(), id: 'missing'));
    await tester.pumpAndSettle();

    expect(find.text('This listing is not available'), findsWidgets);
  });

  testWidgets('retries after a network error', (tester) async {
    final repository = FakeListingsRepository(
      error: const ApiException(message: 'Cannot reach the Adify server.'),
    );
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    expect(find.text('Cannot reach the Adify server.'), findsOneWidget);

    repository.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Banner on a technology blog'), findsOneWidget);
  });

  testWidgets('Message owner starts a chat for another user\'s listing', (
    tester,
  ) async {
    var started = 0;
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: ListingDetailScreen(
          listingId: sampleListing().id,
          repository: FakeListingsRepository(),
          viewerId: 'me',
          onMessageOwner: () async => started++,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('message-owner')));
    await tester.pumpAndSettle();

    expect(started, 1);
  });

  testWidgets('Message owner is hidden on your own listing', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: ListingDetailScreen(
          listingId: sampleListing().id,
          repository: FakeListingsRepository(),
          viewerId: 'owner-1',
          onMessageOwner: () async {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('message-owner')), findsNothing);
  });
}
