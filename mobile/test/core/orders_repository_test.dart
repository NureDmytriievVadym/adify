import 'dart:convert';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/orders/orders_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, dynamic> orderJson({
  String id = 'order-1',
  String status = 'in_progress',
  Object? price = '2500.00',
  Object? amountDue,
  Object? deadline = '2026-12-20',
  List<Map<String, dynamic>>? stages,
  String? chatId = 'chat-1',
  bool isListingOwner = true,
}) => {
  'id': id,
  'status': status,
  'details': 'A 728x90 banner above the fold for one month.',
  'price_uah': price,
  'amount_due_uah': amountDue,
  'deadline': deadline,
  'stages':
      stages ??
      [
        {
          'id': 'stage-1',
          'title': 'Design mockup',
          'deadline': '2026-12-10',
          'completed_at': '2026-12-09T12:00:00Z',
          'completed_by': {
            'id': 'them',
            'display_name': 'Digital Daily',
            'public_slug': null,
            'role': 'provider',
          },
        },
        {
          'id': 'stage-2',
          'title': 'Publish the banner',
          'deadline': '2026-12-18',
          'completed_at': null,
          'completed_by': null,
        },
      ],
  'listing': {
    'id': 'listing-1',
    'title': 'Banner on a technology blog',
    'type': 'offer',
  },
  'chat_id': chatId,
  'is_listing_owner': isListingOwner,
  'customer': {
    'id': 'me',
    'display_name': 'Olena Marchenko',
    'public_slug': null,
    'role': 'customer',
  },
  'provider': {
    'id': 'them',
    'display_name': 'Digital Daily',
    'public_slug': null,
    'role': 'provider',
  },
  'created_at': '2026-12-01T09:00:00Z',
  'paid_at': '2026-12-01T09:30:00Z',
  'work_started_at': '2026-12-02T10:00:00Z',
  'completed_at': null,
  'canceled_at': null,
};

void main() {
  test('parses an order with its parties, listing, and stages', () {
    final order = Order.fromJson(orderJson());

    expect(order.status, OrderStatus.inProgress);
    expect(order.status.label, 'In progress');
    expect(order.priceUah, 2500);
    expect(order.amountDueUah, isNull);
    expect(order.details, startsWith('A 728x90 banner'));
    expect(order.listing.title, 'Banner on a technology blog');
    expect(order.chatId, 'chat-1');
    expect(order.isListingOwner, isTrue);
    expect(order.customer.displayName, 'Olena Marchenko');
    expect(order.customer.initials, 'OM');
    expect(order.provider.displayName, 'Digital Daily');
    expect(order.deadline, DateTime.parse('2026-12-20'));
    expect(order.stages.length, 2);
    expect(order.stages.first.isCompleted, isTrue);
    expect(order.stages.first.completedBy?.displayName, 'Digital Daily');
    expect(order.stages.last.isCompleted, isFalse);
    expect(order.completedStages, 1);
  });

  test('surfaces an amount due while payment is awaited', () {
    final order = Order.fromJson(
      orderJson(
        status: 'awaiting_payment',
        amountDue: '1500.50',
        deadline: null,
      ),
    );

    expect(order.status, OrderStatus.awaitingPayment);
    expect(order.status.label, 'Awaiting payment');
    expect(order.amountDueUah, 1500.5);
    expect(order.deadline, isNull);
  });

  test('rejects an unknown status and a missing party', () {
    expect(
      () => Order.fromJson(orderJson(status: 'archived')),
      throwsFormatException,
    );
    expect(
      () => Order.fromJson(orderJson()..remove('customer')),
      throwsFormatException,
    );
  });

  ApiOrdersRepository repositoryFor(MockClient mock) {
    return ApiOrdersRepository(
      api: ApiClient(
        baseUrl: Uri.parse('http://api.test/api/v1'),
        httpClient: mock,
      ),
    );
  }

  test('myOrders gets the list from /orders', () async {
    late Uri seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response(
          jsonEncode([
            orderJson(),
            orderJson(id: 'order-2', status: 'done', price: 900),
          ]),
          200,
        );
      }),
    );

    final orders = await repository.myOrders();

    expect(seen.path, '/api/v1/orders');
    expect(orders.map((order) => order.id), ['order-1', 'order-2']);
    expect(orders.last.status, OrderStatus.done);
    expect(orders.last.priceUah, 900);
  });

  test('byId gets one order', () async {
    late Uri seen;
    final repository = repositoryFor(
      MockClient((request) async {
        seen = request.url;
        return http.Response(jsonEncode(orderJson(id: 'order-42')), 200);
      }),
    );

    final order = await repository.byId('order-42');

    expect(seen.path, '/api/v1/orders/order-42');
    expect(order.id, 'order-42');
  });

  test('a missing order surfaces the API message', () async {
    final repository = repositoryFor(
      MockClient(
        (_) async => http.Response(
          '{"detail":[{"loc":["path"],"msg":"Order not found","type":"not_found"}]}',
          404,
        ),
      ),
    );

    await expectLater(
      repository.byId('missing'),
      throwsA(
        isA<ApiException>()
            .having((error) => error.statusCode, 'statusCode', 404)
            .having((error) => error.message, 'message', 'Order not found'),
      ),
    );
  });
}
