import 'dart:io';

import 'package:adify_mobile/core/offline/offline_cache.dart';
import 'package:adify_mobile/core/offline/offline_store.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fakes.dart';

void main() {
  Map<String, dynamic> account(String id) => {'id': id};
  String text(Object? data) => data as String;

  group('OfflineCache', () {
    late MemoryOfflineStore store;
    late DateTime now;
    late OfflineCache cache;

    setUp(() {
      store = MemoryOfflineStore();
      now = DateTime.utc(2026, 12, 16, 12);
      cache = OfflineCache(store, now: () => now);
    });

    test('returns what was saved and when', () async {
      await cache.open(account('a'));
      await cache.write(cache.session, 'chats', 'saved');

      final saved = await cache.read('chats', text);

      expect(saved?.value, 'saved');
      expect(saved?.savedAt, now);
      expect(await cache.read('orders', text), isNull);
    });

    test('a change in place keeps the time of the rest', () async {
      await cache.open(account('a'));
      await cache.write(cache.session, 'chats', 'old');
      final savedAt = now;
      now = now.add(const Duration(hours: 1));

      await cache.update(cache.session, 'chats', (data) => '$data+new');
      await cache.update(cache.session, 'missing', (data) => 'new');

      final saved = await cache.read('chats', text);
      expect(saved?.value, 'old+new');
      expect(saved?.savedAt, savedAt);
      expect(await cache.read('missing', text), isNull);
    });

    test('saves nothing before an account is open', () async {
      await cache.write(cache.session, 'chats', 'nobody');

      expect(store.documents, isEmpty);
    });

    test('sign-out deletes the copy and stops late answers', () async {
      await cache.open(account('a'));
      final session = cache.session;
      await cache.write(session, 'chats', 'private');

      await cache.clear();
      await cache.write(session, 'chats', 'late answer');
      expect(store.documents, isEmpty);

      await cache.open(account('b'));
      await cache.write(session, 'chats', 'late answer');
      expect(await cache.read('chats', text), isNull);
    });

    test('a write under way at sign-out does not survive it', () async {
      await cache.open(account('a'));

      final write = cache.write(cache.session, 'chats', 'private');
      final clear = cache.clear();
      await write;
      await clear;

      expect(store.documents, isEmpty);
    });

    test('another account never sees the copy of the previous one', () async {
      await cache.open(account('a'));
      await cache.write(cache.session, 'chats', 'private');

      // The app was closed without signing out, and someone else signed in.
      final restarted = OfflineCache(store);
      await restarted.open(account('b'));

      expect(await restarted.read('chats', text), isNull);
    });

    test('the same account keeps its copy across launches', () async {
      await cache.open(account('a'));
      await cache.write(cache.session, 'chats', 'mine');

      final online = OfflineCache(store);
      await online.open(account('a'));
      expect((await online.read('chats', text))?.value, 'mine');

      final offline = OfflineCache(store);
      expect((await offline.reopen())?['id'], 'a');
      expect((await offline.read('chats', text))?.value, 'mine');
    });

    test('drops a copy it cannot read', () async {
      await cache.open(account('a'));
      store.documents['broken'] = '{"saved_at"';
      await cache.write(cache.session, 'changed', 42);

      expect(await cache.read('broken', text), isNull);
      expect(await cache.read('changed', text), isNull);
      expect(store.documents.keys, ['account']);
    });

    test('keeps only the listed items under a prefix', () async {
      await cache.open(account('a'));
      for (final key in ['chats', 'chat-thread-1', 'chat-thread-2']) {
        await cache.write(cache.session, key, key);
      }

      await cache.retain(cache.session, 'chat-thread-', {'2'});

      expect(store.documents.keys.toSet(), {
        'account',
        'chats',
        'chat-thread-2',
      });
    });

    test('a broken storage only means there is no copy', () async {
      store.broken = true;

      await cache.open(account('a'));
      await cache.write(cache.session, 'chats', 'lost');
      expect(await cache.read('chats', text), isNull);
      expect(await cache.reopen(), isNull);
      await cache.clear();
    });
  });

  group('FileOfflineStore', () {
    late Directory directory;
    late FileOfflineStore store;

    setUp(() async {
      directory = await Directory.systemTemp.createTemp('adify-offline');
      store = FileOfflineStore(directory: () async => directory);
    });

    tearDown(() => directory.delete(recursive: true));

    test('stores, replaces, lists, and deletes documents', () async {
      expect(await store.read('orders'), isNull);
      expect(await store.keys(), isEmpty);

      await store.write('orders', 'one');
      await store.write('orders', 'Два');
      await store.write('chats', 'three');

      expect(await store.read('orders'), 'Два');
      expect((await store.keys()).toSet(), {'orders', 'chats'});

      await store.delete('chats');
      await store.delete('chats');
      expect(await store.keys(), ['orders']);
    });

    test('keeps everything in the folder left out of backups', () async {
      await store.write('orders', 'one');
      expect(
        File('${directory.path}/offline/v1/orders.json').existsSync(),
        isTrue,
      );

      await store.clear();
      expect(directory.listSync(), isEmpty);
      await store.clear();
    });

    test('never turns a key into a path', () async {
      final outside = File('${directory.path}/secret.json')
        ..writeAsStringSync('secret');

      for (final key in ['../../secret', r'..\..\secret', 'a/b', '', '.']) {
        await store.write(key, 'changed');
        expect(await store.read(key), isNull);
        await store.delete(key);
      }

      expect(outside.readAsStringSync(), 'secret');
      expect(await store.keys(), isEmpty);
    });
  });
}
