import 'package:adify_mobile/core/format.dart';
import 'package:adify_mobile/core/listings/listing.dart';
import 'package:flutter_test/flutter_test.dart';

Map<String, dynamic> _json() => {
  'id': '0f1b9c1e-0000-4000-8000-000000000101',
  'type': 'offer',
  'category': 'digital-banner',
  'title': 'Banner on a technology blog',
  'description': 'A banner above the fold for one month.',
  'price_uah': '2500.00',
  'delivery_days': 3,
  'specs': [
    {'label': 'Dimensions', 'value': '728 x 90 px'},
  ],
  'audience': {
    'age_min': 18,
    'age_max': 34,
    'country': 'Ukraine',
    'socioeconomic': null,
    'traits': ['tech-savvy'],
  },
  'owner': {
    'id': 'owner-1',
    'display_name': 'Digital Daily',
    'public_slug': null,
    'role': 'provider',
  },
  'attachments': [
    {
      'id': 'attachment-1',
      'filename': 'brief.pdf',
      'content_type': 'application/pdf',
      'size': 2048,
      'url': '/api/v1/listings/x/attachments/attachment-1',
      'created_at': '2026-12-01T10:00:00Z',
    },
  ],
  'created_at': '2026-12-01T10:00:00Z',
  'status': 'active',
  'expiry_date': '2027-01-01',
  'expires_at': '2027-01-01T21:59:00Z',
  'preset': null,
};

void main() {
  test('parses a listing payload, including string prices', () {
    final listing = Listing.fromJson(_json());

    expect(listing.type, ListingType.offer);
    expect(listing.priceUah, 2500);
    expect(listing.deliveryDays, 3);
    expect(listing.owner.displayName, 'Digital Daily');
    expect(listing.owner.initials, 'DD');
    expect(listing.specs.single.label, 'Dimensions');
    expect(listing.audience?.ageRange, '18–34');
    expect(listing.audience?.traits, ['tech-savvy']);
    expect(listing.attachments.single.filename, 'brief.pdf');
    expect(listing.status, ListingStatus.active);
    expect(listing.expiryDate, DateTime.parse('2027-01-01'));
    expect(listing.isRequest, isFalse);
    expect(listing.amountLabel, 'Price');
  });

  test('a request is a budget, not a price', () {
    final listing = Listing.fromJson({
      ..._json(),
      'type': 'request',
      'price_uah': 900.5,
    });

    expect(listing.isRequest, isTrue);
    expect(listing.amountLabel, 'Budget');
    expect(listing.priceUah, 900.5);
  });

  test('a missing owner is rejected with a clear error', () {
    final json = _json()..remove('owner');

    expect(() => Listing.fromJson(json), throwsFormatException);
  });

  test('an unknown status is rejected', () {
    expect(
      () => Listing.fromJson({..._json(), 'status': 'archived'}),
      throwsFormatException,
    );
  });

  test('parses a page of listings', () {
    final page = ListingPage.fromJson({
      'items': [_json(), _json()],
      'total': 12,
    });

    expect(page.items.length, 2);
    expect(page.total, 12);
  });

  test('formats amounts, days, and delivery like the web client', () {
    expect(formatUah(2500), '2,500 UAH');
    expect(formatUah(1234567.5), '1,234,567.50 UAH');
    expect(formatDay(DateTime(2026, 12, 1)), '1 December 2026');
    expect(formatDelivery(3), '3 days');
    expect(formatDelivery(1), '1 day');
    expect(formatDelivery(null), 'To be agreed');
    expect(prettifySlug('digital-banner'), 'Digital Banner');
  });
}
