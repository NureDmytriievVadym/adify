import 'dart:async';
import 'dart:convert';

import 'package:adify_mobile/core/api/api_client.dart';
import 'package:adify_mobile/core/auth/auth_controller.dart';
import 'package:adify_mobile/core/auth/auth_repository.dart';
import 'package:adify_mobile/core/links/pending_link.dart';
import 'package:adify_mobile/core/push/push_controller.dart';
import 'package:adify_mobile/core/push/push_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import '../support/fakes.dart';

/// ADY-060-T1, T4, T5 without widgets: the token lifecycle against the
/// backend contract, the three ways a tap comes in, and the permission prompt.
void main() {
  const chatId = '9c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a99';
  const orderId = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';

  late List<http.Request> requests;
  late FakePushService service;
  late MemoryPushPromptStore prompts;
  late PendingLink links;
  late AuthController auth;
  late ApiClient api;

  /// Answers for `/push-devices`; everything else is the usual auth flow.
  late Future<http.Response> Function(http.Request) pushDevices;
  var refreshStatus = 200;
  var expiresIn = 900;
  var access = 'access-1';

  setUp(() {
    requests = [];
    service = FakePushService();
    prompts = MemoryPushPromptStore();
    links = PendingLink(site: Uri.parse('https://adify.example'));
    pushDevices = (_) async => http.Response('', 204);
    refreshStatus = 200;
    expiresIn = 900;
    access = 'access-1';
    api = ApiClient(
      baseUrl: Uri.parse('http://api.test/api/v1'),
      httpClient: MockClient((request) async {
        requests.add(request);
        final path = request.url.path;
        if (path.contains('/push-devices')) return pushDevices(request);
        if (path.endsWith('/auth/sign-out')) return http.Response('', 204);
        if (path.endsWith('/auth/refresh') && refreshStatus != 200) {
          return http.Response('{"detail":"Session expired"}', refreshStatus);
        }
        return http.Response(
          tokensJson(access: access, expiresIn: expiresIn),
          200,
        );
      }),
    );
  });

  AuthController authWith({String? storedToken}) {
    final controller = AuthController(
      AuthRepository(api: api, tokens: MemoryTokenStore(storedToken)),
    );
    api.accessTokenProvider = controller.accessToken;
    return controller;
  }

  PushController controllerFor(PushService service) => PushController(
    service: service,
    api: api,
    auth: auth,
    links: links,
    prompts: prompts,
  );

  /// Lets the unawaited registration and prompt run.
  Future<void> settle() async {
    for (var i = 0; i < 20; i++) {
      await Future<void>.delayed(Duration.zero);
    }
  }

  List<http.Request> pushRequests() => [
    for (final request in requests)
      if (request.url.path.contains('/push-devices')) request,
  ];

  group('token', () {
    test('is registered after sign-in, with the platform', () async {
      auth = authWith();
      final push = controllerFor(service);
      await push.start();
      await auth.restoreSession();
      expect(pushRequests(), isEmpty);

      await auth.signIn(email: 'a@b.co', password: 'secret123');
      await settle();

      final put = pushRequests().single;
      expect(put.method, 'PUT');
      expect(put.url.path, '/api/v1/push-devices');
      expect(put.headers['authorization'], 'Bearer access-1');
      expect(jsonDecode(put.body), {
        'token': 'fcm-token-1',
        'platform': 'android',
      });
    });

    test('is registered after a restored session', () async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();

      expect(pushRequests().single.method, 'PUT');
    });

    test('is registered again when Firebase rotates it', () async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();

      service.rotateToken('fcm-token-2');
      await settle();

      final puts = pushRequests();
      expect(puts, hasLength(2));
      expect(jsonDecode(puts.last.body)['token'], 'fcm-token-2');
    });

    test('a rotation while signed out is not sent', () async {
      auth = authWith();
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);

      service.rotateToken('fcm-token-2');
      await settle();

      expect(pushRequests(), isEmpty);
    });

    test(
      'sign-out removes it before the session ends, then at Firebase',
      () async {
        auth = authWith(storedToken: 'refresh-1');
        final push = controllerFor(service);
        await Future.wait([auth.restoreSession(), push.start()]);
        await settle();
        service.rotateToken('fcm:token/1');
        await settle();

        await auth.signOut();
        await settle();

        final paths = [for (final r in requests) '${r.method} ${r.url.path}'];
        final delete = paths.indexOf(
          'DELETE /api/v1/push-devices/${Uri.encodeComponent('fcm:token/1')}',
        );
        expect(delete, isNonNegative);
        expect(
          paths.indexOf('POST /api/v1/auth/sign-out'),
          greaterThan(delete),
        );
        final deleteRequest = pushRequests().last;
        expect(deleteRequest.headers['authorization'], 'Bearer access-1');
        expect(auth.status, AuthStatus.signedOut);
        expect(service.deletedTokens, 1);
      },
    );

    test('sign-out goes ahead when the server refuses the removal', () async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();
      pushDevices = (_) async => http.Response('{"detail":"Down"}', 503);

      await auth.signOut();

      expect(auth.status, AuthStatus.signedOut);
      expect(pushRequests().last.method, 'DELETE');
    });

    test('sign-out goes ahead offline', () async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();
      pushDevices = (_) async => throw http.ClientException('offline');

      await auth.signOut();

      expect(auth.status, AuthStatus.signedOut);
    });

    testWidgets('sign-out does not wait for a removal that hangs', (
      tester,
    ) async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await tester.runAsync(
        () => Future.wait([auth.restoreSession(), push.start()]),
      );
      await tester.runAsync(settle);
      final never = Completer<http.Response>();
      pushDevices = (_) => never.future;

      var done = false;
      unawaited(auth.signOut().then((_) => done = true));
      await tester.pump(const Duration(seconds: 2));
      expect(done, isFalse);
      await tester.pump(AuthController.beforeSignOutTimeout);

      expect(done, isTrue);
      expect(auth.status, AuthStatus.signedOut);
      // The API client's own timeout ends the hanging request.
      await tester.pump(const Duration(seconds: 30));
    });

    test('an expired session drops the token at Firebase', () async {
      // Access tokens that are due at once, so the next call refreshes.
      expiresIn = 0;
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();
      final before = pushRequests().length;

      refreshStatus = 401;
      await expectLater(auth.accessToken(), throwsA(anything));
      await settle();

      expect(auth.status, AuthStatus.signedOut);
      expect(service.deletedTokens, 1);
      // Without a session the backend cannot be asked to remove it.
      expect(pushRequests().length, before);
    });

    test('the next account waits for the old token to be deleted', () async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();
      service.deleteGate = Completer<void>();

      await auth.signOut();
      access = 'access-2';
      await auth.signIn(email: 'b@b.co', password: 'secret123');
      await settle();
      expect(service.deletedTokens, 1);
      expect(pushRequests().last.method, 'DELETE');

      service.deleteGate!.complete();
      await settle();

      final put = pushRequests().last;
      expect(put.method, 'PUT');
      expect(put.headers['authorization'], 'Bearer access-2');
      expect(jsonDecode(put.body)['token'], 'fcm-token-after-delete-1');
      expect(pushRequests().where((r) => r.method == 'PUT'), hasLength(2));
    });

    test('a failed deletion does not stop the next registration', () async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();
      service.failDelete = true;

      await auth.signOut();
      await auth.signIn(email: 'b@b.co', password: 'secret123');
      await settle();

      // The token still works, so it moves to the new account.
      expect(pushRequests().last.method, 'PUT');
      expect(jsonDecode(pushRequests().last.body)['token'], 'fcm-token-1');
    });

    testWidgets('a deletion that hangs holds registration only for a while', (
      tester,
    ) async {
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await tester.runAsync(
        () => Future.wait([auth.restoreSession(), push.start()]),
      );
      await tester.runAsync(settle);
      service.deleteGate = Completer<void>();

      unawaited(
        auth.signOut().then(
          (_) => auth.signIn(email: 'b@b.co', password: 'secret123'),
        ),
      );
      await tester.pump();
      expect(auth.status, AuthStatus.signedIn);
      expect(pushRequests().last.method, 'DELETE');

      await tester.pump(PushController.forgetTokenTimeout);
      await tester.pump();
      expect(pushRequests().last.method, 'PUT');
      expect(jsonDecode(pushRequests().last.body)['token'], 'fcm-token-1');

      // It went through after all and took the registered token with it.
      service.deleteGate!.complete();
      await tester.pump();
      await tester.pump();
      expect(pushRequests().last.method, 'PUT');
      expect(
        jsonDecode(pushRequests().last.body)['token'],
        'fcm-token-after-delete-1',
      );
    });

    test('a failed registration is retried on resume', () async {
      pushDevices = (_) async => throw http.ClientException('offline');
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();
      expect(pushRequests(), hasLength(1));

      pushDevices = (_) async => http.Response('', 204);
      await push.resume();
      await push.resume();

      // Once it got through, resuming does not register again.
      expect(pushRequests(), hasLength(2));
    });
  });

  group('taps', () {
    setUp(() => auth = authWith());

    test('the push that started Adify opens its link', () async {
      service.launch = const PushMessage(
        kind: 'dispute_evidence_reminder',
        link: '/orders/$orderId',
      );
      await controllerFor(service).start();

      expect(links.route, '/orders/$orderId');
      expect(links.opened, isTrue);
    });

    test('a tap while Adify was in the background opens its link', () async {
      await controllerFor(service).start();

      service.tapInBackground(
        const PushMessage(kind: 'chat_message', link: '/chats/$chatId'),
      );
      await settle();

      expect(links.route, '/chats/$chatId');
      expect(links.opened, isTrue);
    });

    test('a push in front is shown, and its tap opens its link', () async {
      await controllerFor(service).start();
      const message = PushMessage(
        title: 'Digital Daily',
        body: 'Is the banner ready?',
        channel: 'chats',
        tag: 'chat-$chatId',
        kind: 'chat_message',
        link: '/chats/$chatId',
      );

      service.receiveInFront(message);
      await settle();
      expect(service.shown.single, same(message));
      expect(links.route, isNull);

      service.tapShown(message);
      await settle();
      expect(links.route, '/chats/$chatId');
    });

    const noLink = PushMessage(kind: 'report_resolved');

    test('a tap without a link opens home (start)', () async {
      service.launch = noLink;
      await controllerFor(service).start();

      expect(links.route, '/');
      expect(links.opened, isTrue);
    });

    test('a tap without a link opens home (background)', () async {
      await controllerFor(service).start();
      service.tapInBackground(noLink);
      await settle();

      expect(links.route, '/');
      expect(links.opened, isTrue);
    });

    test('a tap without a link opens home (in front)', () async {
      await controllerFor(service).start();
      service.receiveInFront(noLink);
      await settle();
      service.tapShown(service.shown.single);
      await settle();

      expect(links.route, '/');
      expect(links.opened, isTrue);
    });

    test('a website page the app lacks opens the website', () async {
      final actions = FakeLinkActions();
      links = PendingLink(
        site: Uri.parse('https://adify.example'),
        actions: actions,
      );
      await controllerFor(service).start();

      service.tapInBackground(
        const PushMessage(kind: 'listings_expired', link: '/listings/mine'),
      );
      await settle();

      expect(links.route, isNull);
      expect(
        actions.opened.single.toString(),
        'https://adify.example/listings/mine',
      );
    });
  });

  group('permission', () {
    test('is not asked at launch', () async {
      auth = authWith();
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();

      expect(service.prompts, 0);
    });

    test('is asked once, after the first sign-in', () async {
      service = FakePushService(enabled: false, grant: false);
      auth = authWith();
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      expect(push.status, PushStatus.off);

      await auth.signIn(email: 'a@b.co', password: 'secret123');
      await settle();
      expect(service.prompts, 1);
      expect(push.status, PushStatus.off);

      await auth.signOut();
      await auth.signIn(email: 'a@b.co', password: 'secret123');
      await settle();
      expect(service.prompts, 1);
      // Denied, the token is still registered: turning notifications on in
      // settings later needs nothing else.
      expect(pushRequests().where((r) => r.method == 'PUT'), hasLength(2));
    });

    test('granted, the status turns on', () async {
      service = FakePushService(enabled: false, grant: true);
      auth = authWith();
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);

      await auth.signIn(email: 'a@b.co', password: 'secret123');
      await settle();

      expect(push.status, PushStatus.on);
    });

    test('an install that asked before does not ask again', () async {
      prompts = MemoryPushPromptStore(wasAsked: true);
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();

      expect(service.prompts, 0);
    });

    test('resume picks up notifications turned on in settings', () async {
      service = FakePushService(enabled: false);
      auth = authWith();
      final push = controllerFor(service);
      await push.start();
      expect(push.status, PushStatus.off);

      service.enabled = true;
      await push.resume();

      expect(push.status, PushStatus.on);
    });

    test('Open settings opens them', () async {
      auth = authWith();
      final push = controllerFor(service);
      await push.start();

      await push.openSettings();

      expect(service.settingsOpened, 1);
    });
  });

  group('without Firebase', () {
    test('push is unavailable and nothing is registered', () async {
      auth = authWith();
      final push = controllerFor(const DisabledPushService());
      await Future.wait([auth.restoreSession(), push.start()]);

      await auth.signIn(email: 'a@b.co', password: 'secret123');
      await settle();
      await push.resume();
      await auth.signOut();

      expect(push.status, PushStatus.unavailable);
      expect(pushRequests(), isEmpty);
      expect(auth.beforeSignOut, isNull);
    });

    test('options Firebase rejects leave push unavailable', () async {
      service.failStart = true;
      auth = authWith(storedToken: 'refresh-1');
      final push = controllerFor(service);
      await Future.wait([auth.restoreSession(), push.start()]);
      await settle();

      expect(push.status, PushStatus.unavailable);
      expect(pushRequests(), isEmpty);
      expect(service.prompts, 0);
    });
  });

  group('channels', () {
    test('the backend channel is used when the app knows it', () {
      expect(
        const PushMessage(channel: 'disputes', kind: 'chat_message').showOn,
        PushChannel.disputes,
      );
    });

    test('otherwise the backend rule picks it from the kind', () {
      expect(const PushMessage(kind: 'chat_started').showOn, PushChannel.chats);
      expect(
        const PushMessage(kind: 'dispute_opened').showOn,
        PushChannel.disputes,
      );
      expect(
        const PushMessage(kind: 'price_change_proposed').showOn,
        PushChannel.orders,
      );
      expect(const PushMessage().showOn, PushChannel.orders);
    });

    test('the ids are the backend channel ids', () {
      expect(
        [for (final c in PushChannel.values) c.id],
        ['chats', 'orders', 'disputes'],
      );
    });
  });
}
