import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/listings/listing.dart';
import 'package:adify_mobile/core/listings/listing_filters.dart';
import 'package:adify_mobile/core/theme/app_theme.dart';
import 'package:adify_mobile/features/listings/listings_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../support/fakes.dart';

void main() {
  Widget harness(
    FakeListingsRepository repository, {
    ValueChanged<Listing>? onOpen,
  }) => MaterialApp(
    theme: AppTheme.light(),
    home: ListingsScreen(
      repository: repository,
      onOpenListing: onOpen ?? (_) {},
    ),
  );

  testWidgets('shows listings with amount, category, and count', (
    tester,
  ) async {
    await tester.pumpWidget(harness(FakeListingsRepository()));
    await tester.pumpAndSettle();

    expect(find.text('Banner on a technology blog'), findsOneWidget);
    expect(find.text('2,500 UAH'), findsOneWidget);
    expect(find.text('Digital banner'), findsOneWidget);
    expect(find.text('1 listing'), findsOneWidget);
    expect(find.text('Offer'), findsOneWidget);
  });

  testWidgets('opens the tapped listing', (tester) async {
    Listing? opened;
    await tester.pumpWidget(
      harness(FakeListingsRepository(), onOpen: (listing) => opened = listing),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Banner on a technology blog'));
    await tester.pump();

    expect(opened?.id, sampleListing().id);
  });

  testWidgets('shows an empty state when nothing matches', (tester) async {
    await tester.pumpWidget(
      harness(FakeListingsRepository(items: [], total: 0)),
    );
    await tester.pumpAndSettle();

    expect(find.text('No listings match'), findsOneWidget);
  });

  testWidgets('shows an error and retries', (tester) async {
    final repository = FakeListingsRepository(
      error: const ApiException(message: 'Cannot reach the Adify server.'),
    );
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    expect(find.text('The listings could not be loaded'), findsOneWidget);
    expect(find.text('Cannot reach the Adify server.'), findsOneWidget);

    repository.error = null;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Banner on a technology blog'), findsOneWidget);
  });

  testWidgets('search is debounced and becomes a filter', (tester) async {
    final repository = FakeListingsRepository();
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();
    expect(repository.browseCalls, 1);

    await tester.enterText(
      find.byKey(const ValueKey('listing-search')),
      'banner',
    );
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();

    expect(repository.browseCalls, 2);
    expect(repository.lastFilters?.query, 'banner');
    expect(find.text('1 listing for “banner”'), findsOneWidget);
  });

  testWidgets('applies price filters from the sheet', (tester) async {
    final repository = FakeListingsRepository();
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('listing-filters')));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const ValueKey('filter-price-min')),
      '100',
    );
    await tester.tap(find.text('Show results'));
    await tester.pumpAndSettle();

    expect(repository.lastFilters?.priceMin, '100');
    expect(find.byTooltip('Filters · 1 active'), findsOneWidget);
    expect(find.byKey(const ValueKey('filter-badge')), findsOneWidget);
    expect(find.text('1'), findsOneWidget);
  });

  testWidgets('filters and sort sit inside the search field', (tester) async {
    await tester.pumpWidget(harness(FakeListingsRepository()));
    await tester.pumpAndSettle();

    final search = find.byKey(const ValueKey('listing-search'));
    expect(
      find.descendant(
        of: search,
        matching: find.byKey(const ValueKey('listing-filters')),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(of: search, matching: find.byIcon(Icons.swap_vert)),
      findsOneWidget,
    );
    expect(find.text('Filters'), findsNothing);
  });

  testWidgets('rejects an inverted price range without closing the sheet', (
    tester,
  ) async {
    final repository = FakeListingsRepository();
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('listing-filters')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('filter-price-min')),
      '500',
    );
    await tester.enterText(
      find.byKey(const ValueKey('filter-price-max')),
      '100',
    );
    await tester.tap(find.text('Show results'));
    await tester.pumpAndSettle();

    expect(find.text('The minimum price exceeds the maximum.'), findsOneWidget);
    expect(find.text('Show results'), findsOneWidget);
    expect(repository.lastFilters?.priceMin, '');
  });

  testWidgets('changes the sort order', (tester) async {
    final repository = FakeListingsRepository();
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.swap_vert));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Price: low to high').last);
    await tester.pumpAndSettle();

    expect(repository.lastFilters?.sort, ListingSort.priceAsc);
  });

  testWidgets('loads another page with the next offset', (tester) async {
    final items = [
      for (var i = 0; i < 20; i++)
        sampleListing(id: 'listing-$i', title: 'Listing $i'),
    ];
    final repository = FakeListingsRepository(items: items, total: 25);
    await tester.pumpWidget(harness(repository));
    await tester.pumpAndSettle();

    await tester.scrollUntilVisible(
      find.text('Load more (5)'),
      400,
      scrollable: find
          .descendant(
            of: find.byType(ListView),
            matching: find.byType(Scrollable),
          )
          .first,
    );
    expect(find.text('Load more (5)'), findsOneWidget);
    await tester.tap(find.text('Load more (5)'));
    await tester.pumpAndSettle();

    expect(repository.lastOffset, 20);
    expect(repository.lastLimit, 20);
  });
}
