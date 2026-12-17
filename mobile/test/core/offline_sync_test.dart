import 'dart:convert';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/chats/chats_repository.dart';
import 'package:adify_mobile/core/offline/offline_cache.dart';
import 'package:adify_mobile/core/orders/orders_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../support/fakes.dart';

const _party = {
  'id': 'them',
  'display_name': 'Digital Daily',
  'role': 'provider',
};

Map<String, dynamic> _chat(String id) => {
  'id': id,
  'listing': null,
  'counterpart': _party,
  'created_at': '2026-12-01T10:00:00Z',
};

Map<String, dynamic> _message(String id, {bool unread = false}) => {
  'id': id,
  'author_id': 'them',
  'text': 'Message $id',
  'created_at': '2026-12-01T10:30:00Z',
  'unread': unread,
  'attachments': <Object>[],
};

Map<String, dynamic> _order(String id, {String status = 'in_progress'}) => {
  'id': id,
  'status': status,
  'details': 'Details of $id',
  'price_uah': '2500.00',
  'stages': <Object>[],
  'listing': {'id': 'listing-1', 'title': 'Banner', 'type': 'offer'},
  'is_listing_owner': false,
  'customer': _party,
  'provider': _party,
  'created_at': '2026-12-01T09:00:00Z',
};

/// A small server whose answers a test can change, and which can disappear.
class _Server {
  bool up = true;
  bool rejectRefresh = false;
  final Map<String, Object?> answers = {};
  final List<String> requests = [];

  late final ApiClient api = ApiClient(
    baseUrl: Uri.parse('http://api.test/api/v1'),
    httpClient: MockClient((request) async {
      if (!up) throw http.ClientException('offline');
      final path = request.url.path.replaceFirst('/api/v1', '');
      requests.add(path);
      if (rejectRefresh && path == '/auth/refresh') {
        return http.Response('{"detail":"Refresh token is invalid"}', 401);
      }
      if (!answers.containsKey(path)) return http.Response('{}', 404);
      return http.Response(
        jsonEncode(answers[path]),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    }),
  );
}

void main() {
  late _Server server;
  late MemoryOfflineStore store;
  late OfflineCache cache;

  setUp(() async {
    server = _Server();
    store = MemoryOfflineStore();
    cache = OfflineCache(store);
    await cache.open({'id': 'me'});
  });

  group('chats', () {
    late ApiChatsRepository chats;

    setUp(() {
      chats = ApiChatsRepository(api: server.api, offline: cache);
      server.answers.addAll({
        '/chats': [_chat('1'), _chat('2')],
        '/chats/unread-count': {
          'count': 1,
          'by_chat': {'2': 1},
        },
        '/chats/1': {
          ..._chat('1'),
          'messages': [_message('a')],
        },
        '/chats/2': {
          ..._chat('2'),
          'messages': [_message('b', unread: true)],
        },
      });
    });

    test('open offline without having been opened before', () async {
      final list = await chats.chats();
      await chats.saveThreads(list, unread: await chats.unreadSummary());
      server.up = false;

      expect((await chats.savedChats())?.value, hasLength(2));
      expect((await chats.savedUnreadSummary())?.forChat('2'), 1);
      final thread = await chats.savedThread('2');
      expect(thread?.value.messages.single.text, 'Message b');
    });

    test('only threads with news are saved again', () async {
      final list = await chats.chats();
      await chats.saveThreads(list, unread: await chats.unreadSummary());
      server.requests.clear();

      await chats.saveThreads(list, unread: await chats.unreadSummary());
      expect(server.requests, ['/chats/unread-count']);

      server.answers['/chats/unread-count'] = {
        'count': 2,
        'by_chat': {'1': 1, '2': 1},
      };
      server.answers['/chats/1'] = {
        ..._chat('1'),
        'messages': [_message('a'), _message('c', unread: true)],
      };
      await chats.saveThreads(list, unread: await chats.unreadSummary());

      expect(server.requests.last, '/chats/1');
      expect((await chats.savedThread('1'))?.value.messages, hasLength(2));
    });

    test('sent and read messages reach the copy', () async {
      await chats.thread('2');
      server.answers['/chats/2/messages'] = _message('mine');
      server.answers['/chats/2/read'] = null;

      await chats.sendText('2', 'Message mine');
      await chats.markRead('2', ['b']);

      final messages = (await chats.savedThread('2'))!.value.messages;
      expect([for (final message in messages) message.id], ['b', 'mine']);
      expect(messages.first.unread, isFalse);
    });

    test('a chat that is gone loses its copy', () async {
      await chats.thread('1');
      await chats.thread('2');

      server.answers['/chats'] = [_chat('2')];
      await chats.chats();
      expect(await chats.savedThread('1'), isNull);

      server.answers.remove('/chats/2');
      await expectLater(chats.thread('2'), throwsA(isA<ApiException>()));
      expect(await chats.savedThread('2'), isNull);
    });

    test('a lost connection keeps the copy and ends saving ahead', () async {
      final list = await chats.chats();
      await chats.thread('1');
      server.up = false;

      await expectLater(chats.thread('1'), throwsA(isA<ApiException>()));
      await chats.saveThreads(list);

      expect((await chats.savedThread('1'))?.value.messages, hasLength(1));
      expect(await chats.savedThread('2'), isNull);
    });
  });

  group('orders', () {
    late ApiOrdersRepository orders;

    setUp(() {
      orders = ApiOrdersRepository(api: server.api, offline: cache);
      server.answers['/orders'] = [
        _order('1'),
        _order('2', status: 'done'),
        _order('3', status: 'awaiting_payment'),
      ];
    });

    test('saves the active ones, which then open offline', () async {
      expect(await orders.myOrders(), hasLength(3));

      final saved = await orders.savedOrders();
      expect([for (final order in saved!.value) order.id], ['1', '3']);
      expect((await orders.savedOrder('3'))?.value.details, 'Details of 3');
      expect(await orders.savedOrder('2'), isNull);
    });

    test('an opened order is newer than the list', () async {
      await orders.myOrders();
      server.answers['/orders/1'] = _order('1', status: 'in_review');
      await orders.byId('1');
      expect((await orders.savedOrder('1'))?.value.status.label, 'In review');

      server.answers['/orders'] = [_order('1', status: 'disputed')];
      await orders.myOrders();
      expect((await orders.savedOrder('1'))?.value.status.label, 'Disputed');
    });

    test('an order with new evidence replaces its copy', () async {
      await orders.myOrders();
      server.answers['/orders/1/evidence'] = {
        ..._order('1'),
        'details': 'With evidence',
      };
      await orders.addEvidence('1', note: 'Done');
      expect((await orders.savedOrder('1'))?.value.details, 'With evidence');
    });

    test('an order that ended or is gone leaves the copy', () async {
      await orders.myOrders();
      server.answers['/orders/1'] = _order('1', status: 'done');

      await orders.byId('1');
      await expectLater(orders.byId('3'), throwsA(isA<ApiException>()));

      expect((await orders.savedOrders())?.value, isEmpty);
      expect(await orders.savedOrder('1'), isNull);
    });
  });

  group('session', () {
    late MemoryTokenStore tokens;

    AuthRepository launch() => AuthRepository(
      api: server.api,
      tokens: tokens,
      offline: OfflineCache(store),
    );

    setUp(() async {
      tokens = MemoryTokenStore();
      server.answers['/auth/sign-in'] = jsonDecode(tokensJson());
      server.answers['/auth/refresh'] = jsonDecode(
        tokensJson(access: 'access-2', refresh: 'refresh-2'),
      );
      await launch().signIn(email: 'a@b.co', password: 'secret123');
      store.documents['chats'] =
          '{"saved_at":"2026-12-16T12:00:00Z","data":[]}';
    });

    test('survives a launch without a network, then refreshes', () async {
      server.up = false;
      final auth = launch();

      final session = await auth.restore();

      expect(session?.account.displayName, 'Olena Marchenko');
      expect(tokens.token, 'refresh-1');
      await expectLater(auth.accessToken(), throwsA(isA<ApiException>()));

      server.up = true;
      expect(await auth.accessToken(), 'access-2');
      expect(tokens.token, 'refresh-2');
      expect(store.documents, contains('chats'));
    });

    test('rejected after an offline launch, it ends with its copy', () async {
      server.up = false;
      final auth = launch();
      await auth.restore();
      var expired = false;
      auth.onSessionExpired = () => expired = true;

      server
        ..up = true
        ..rejectRefresh = true;
      await expectLater(auth.accessToken(), throwsA(isA<ApiException>()));

      expect(expired, isTrue);
      expect(tokens.token, isNull);
      expect(store.documents, isEmpty);
    });

    test('sign-out deletes the copy, also offline', () async {
      final auth = launch();
      await auth.restore();
      server.up = false;

      await auth.signOut();

      expect(store.documents, isEmpty);
    });
  });
}
