import 'dart:convert';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/listings/listing.dart';
import 'package:adify_mobile/core/listings/listing_filters.dart';
import 'package:adify_mobile/core/listings/listings_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  ApiListingsRepository repositoryFor(MockClient mock) => ApiListingsRepository(
    api: ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: mock,
    ),
  );

  test('browse sends every filter as a query parameter', () async {
    late Uri seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response('{"items":[],"total":0}', 200);
      }),
    );

    await repository.browse(
      const ListingFilters(
        query: '  banner ',
        type: ListingType.offer,
        category: 'digital-banner',
        priceMin: '100',
        priceMax: '500.50',
        deliveryMax: '7',
        ageMin: '18',
        ageMax: '34',
        country: ' Ukraine ',
        socioeconomic: 'middle',
        traits: ['tech', 'sports'],
        sort: ListingSort.priceAsc,
      ),
      limit: 20,
      offset: 40,
    );

    final query = seen.queryParametersAll;
    expect(seen.path, '/api/v1/listings');
    expect(query['q'], ['banner']);
    expect(query['type'], ['offer']);
    expect(query['category'], ['digital-banner']);
    expect(query['price_min'], ['100']);
    expect(query['price_max'], ['500.50']);
    expect(query['delivery_max'], ['7']);
    expect(query['age_min'], ['18']);
    expect(query['age_max'], ['34']);
    expect(query['country'], ['Ukraine']);
    expect(query['socioeconomic'], ['middle']);
    expect(query['traits'], ['tech', 'sports']);
    expect(query['sort'], ['price_asc']);
    expect(query['limit'], ['20']);
    expect(query['offset'], ['40']);
  });

  test('browse omits empty filters and the default sort', () async {
    late Uri seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response('{"items":[],"total":0}', 200);
      }),
    );

    await repository.browse(const ListingFilters());

    expect(seen.queryParameters.keys, unorderedEquals(['limit']));
    expect(seen.queryParameters['limit'], '20');
  });

  test('browse parses the page', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async => http.Response(
          jsonEncode({
            'items': [
              {
                'id': 'listing-1',
                'type': 'offer',
                'category': 'digital-banner',
                'title': 'Banner',
                'description': 'A banner.',
                'price_uah': '2500.00',
                'delivery_days': 3,
                'specs': [],
                'audience': null,
                'owner': {
                  'id': 'owner-1',
                  'display_name': 'Digital Daily',
                  'role': 'provider',
                },
                'attachments': [],
                'created_at': '2026-12-01T10:00:00Z',
                'status': 'active',
                'expiry_date': '2027-01-01',
                'expires_at': '2027-01-01T21:59:00Z',
              },
            ],
            'total': 4,
          }),
          200,
        ),
      ),
    );

    final page = await repository.browse(const ListingFilters());

    expect(page.total, 4);
    expect(page.items.single.title, 'Banner');
  });

  test('categories are sorted by position', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async => http.Response(
          jsonEncode([
            {
              'slug': 'second',
              'name': 'Second',
              'active': true,
              'position': 1,
              'preset': {},
            },
            {
              'slug': 'first',
              'name': 'First',
              'active': true,
              'position': 0,
              'preset': {},
            },
          ]),
          200,
        ),
      ),
    );

    final categories = await repository.categories();

    expect(categories.map((category) => category.slug), ['first', 'second']);
  });

  test('byId hits the listing detail path', () async {
    late Uri seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response(
          jsonEncode({
            'id': 'listing-42',
            'type': 'request',
            'category': 'digital-banner',
            'title': 'Need a banner',
            'description': 'Looking for a banner.',
            'price_uah': '800.00',
            'delivery_days': null,
            'specs': [],
            'audience': null,
            'owner': {
              'id': 'owner-2',
              'display_name': 'Olena',
              'role': 'customer',
            },
            'attachments': [],
            'created_at': '2026-12-01T10:00:00Z',
            'status': 'active',
            'expiry_date': '2027-01-01',
            'expires_at': '2027-01-01T21:59:00Z',
          }),
          200,
        );
      }),
    );

    final listing = await repository.byId('listing-42');

    expect(seen.path, '/api/v1/listings/listing-42');
    expect(listing.isRequest, isTrue);
    expect(listing.owner.role, 'customer');
  });

  test('a missing listing surfaces the API message', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async => http.Response(
          '{"detail":[{"loc":["body"],"msg":"Listing not found","type":"not_found"}]}',
          404,
        ),
      ),
    );

    await expectLater(
      repository.byId('missing'),
      throwsA(
        isA<ApiException>()
            .having((error) => error.statusCode, 'statusCode', 404)
            .having((error) => error.message, 'message', 'Listing not found'),
      ),
    );
  });
}
