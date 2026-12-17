import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/offline/connection_monitor.dart';
import 'package:adify_mobile/core/offline/loaded.dart';
import 'package:adify_mobile/core/offline/offline_cache.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fakes.dart';

void main() {
  group('ConnectionMonitor', () {
    testWidgets('asks again every few seconds until the server answers', (
      tester,
    ) async {
      final connection = FakeConnection();
      final monitor = connection.monitor;
      var changes = 0;
      void listener() => changes++;
      monitor.addListener(listener);

      connection.goOffline();
      expect(monitor.isOffline, isTrue);
      expect(changes, 1);

      await tester.pump(const Duration(seconds: 5));
      await tester.pump(const Duration(seconds: 5));
      expect(connection.probes, 2);
      expect(monitor.isOffline, isTrue);

      connection.networkUp = true;
      await tester.pump(const Duration(seconds: 5));
      expect(monitor.isOffline, isFalse);
      expect(changes, 2);

      await tester.pump(const Duration(minutes: 1));
      expect(connection.probes, 3);
      monitor.removeListener(listener);
    });

    testWidgets('does not ask in the background or without a screen', (
      tester,
    ) async {
      final connection = FakeConnection();
      final monitor = connection.monitor;
      void listener() {}
      monitor.addListener(listener);
      connection.goOffline();

      monitor.pause();
      await tester.pump(const Duration(minutes: 1));
      expect(connection.probes, 0);

      await monitor.resume();
      expect(connection.probes, 1);

      monitor.removeListener(listener);
      await tester.pump(const Duration(minutes: 1));
      expect(connection.probes, 1);
    });

    test('coming back to the app notices a lost connection', () async {
      final connection = FakeConnection()..networkUp = false;
      expect(connection.monitor.isOffline, isFalse);

      await connection.monitor.resume();

      expect(connection.monitor.isOffline, isTrue);
    });

    test('an error status still means the server is there', () async {
      final monitor = ConnectionMonitor(
        probe: () async =>
            throw const ApiException(statusCode: 503, message: 'Maintenance'),
      )..report(reachable: false);

      await monitor.check();

      expect(monitor.isOffline, isFalse);
    });
  });

  group('loadOrSaved', () {
    final savedAt = DateTime.utc(2026, 12, 16, 12);
    Future<Saved<String>?> saved() async => Saved('copy', savedAt);

    test('prefers the server', () async {
      final loaded = await loadOrSaved(
        connection: null,
        current: null,
        fetch: () async => 'fresh',
        saved: saved,
      );

      expect(loaded.value, 'fresh');
      expect(loaded.fromDevice, isFalse);
      expect(loaded.problem, isNull);
    });

    test('opens the copy when the server is out of reach', () async {
      final loaded = await loadOrSaved(
        connection: null,
        current: null,
        fetch: () async => throw const ApiException.noConnection(),
        saved: saved,
      );

      expect(loaded.value, 'copy');
      expect(loaded.updatedAt, savedAt);
      expect(loaded.fromDevice, isTrue);
      expect(loaded.problem?.isNoConnection, isTrue);
    });

    test('does not wait for a request while offline', () async {
      final connection = FakeConnection()..goOffline();
      var requests = 0;

      final loaded = await loadOrSaved(
        connection: connection.monitor,
        current: null,
        fetch: () async {
          requests++;
          return 'fresh';
        },
        saved: saved,
      );

      expect(loaded.value, 'copy');
      expect(requests, 0);
      expect(connection.probes, 0);
    });

    test('a refresh while offline checks the connection first', () async {
      final connection = FakeConnection()..goOffline();
      final current = Loaded('on screen', updatedAt: savedAt);
      Future<Loaded<String>> refresh() => loadOrSaved(
        connection: connection.monitor,
        current: current,
        fetch: () async => 'fresh',
        saved: saved,
      );

      final still = await refresh();
      expect(still.value, 'on screen');
      expect(still.updatedAt, savedAt);

      connection.networkUp = true;
      expect((await refresh()).value, 'fresh');
    });

    test('a copy never hides "not found"', () async {
      await expectLater(
        loadOrSaved(
          connection: null,
          current: Loaded('on screen', updatedAt: savedAt),
          fetch: () async =>
              throw const ApiException(statusCode: 404, message: 'Not found.'),
          saved: saved,
        ),
        throwsA(isA<ApiException>()),
      );
    });

    test('reports the problem when nothing was saved', () async {
      await expectLater(
        loadOrSaved<String>(
          connection: null,
          current: null,
          fetch: () async => throw const ApiException.noConnection(),
          saved: () async => null,
        ),
        throwsA(isA<ApiException>()),
      );
    });
  });
}
