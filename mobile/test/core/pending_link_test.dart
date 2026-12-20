import 'package:adify_mobile/core/links/pending_link.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fakes.dart';

/// ADY-063-T2: the holder that push taps and the router share.
void main() {
  const order = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';
  final site = Uri.parse('https://adify.example');

  late FakeLinkActions actions;
  late PendingLink pending;
  late int notified;

  setUp(() {
    actions = FakeLinkActions();
    pending = PendingLink(site: site, actions: actions);
    notified = 0;
    pending.addListener(() => notified++);
  });

  test('open keeps the route and notifies; take hands it out once', () {
    pending.open('https://adify.example/orders/SltsfY6fSgucHS4_SltsfQ');

    expect(pending.route, '/orders/$order');
    expect(notified, 1);
    expect(pending.take(), '/orders/$order');
    expect(pending.take(), isNull);
    expect(notified, 1);
  });

  test('a later link replaces a waiting one', () {
    pending
      ..open('/orders/$order')
      ..open('/listings/0f1b9c1e-0000-4000-8000-000000000101');

    expect(pending.take(), '/listings/0f1b9c1e-0000-4000-8000-000000000101');
  });

  test('a site page the app does not have opens the website', () {
    pending.open('/listings/mine');

    expect(pending.route, isNull);
    expect(notified, 0);
    expect(
      actions.opened.single.toString(),
      'https://adify.example/listings/mine',
    );
  });

  test('links to other hosts and junk are ignored', () {
    pending
      ..open('https://evil.example/orders/$order')
      ..open('not a link');

    expect(pending.route, isNull);
    expect(notified, 0);
    expect(actions.opened, isEmpty);
  });

  test('hold keeps a route without notifying', () {
    pending.hold('/orders/$order');

    expect(notified, 0);
    expect(pending.take(), '/orders/$order');
  });
}
