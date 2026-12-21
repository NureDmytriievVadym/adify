import 'package:adify_mobile/core/links/app_link.dart';
import 'package:flutter_test/flutter_test.dart';

/// ADY-063-T2: reading web links as app routes.
void main() {
  final site = Uri.parse('https://adify.example');

  const order = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';
  const orderCompact = 'SltsfY6fSgucHS4_SltsfQ';
  const chat = '9c1f1d0e-5c3a-4a53-9f37-1d2f5b8c9a99';
  const chatCompact = 'nB8dDlw6SlOfNx0vW4yamQ';
  const listing = '0f1b9c1e-0000-4000-8000-000000000101';

  group('route', () {
    test('a dispute email link opens the order', () {
      expect(
        AppLink.route('https://adify.example/orders/$order', site: site),
        '/orders/$order',
      );
      expect(AppLink.route('/orders/$order'), '/orders/$order');
    });

    test('compact web IDs become UUIDs', () {
      expect(AppLink.route('/orders/$orderCompact'), '/orders/$order');
      expect(AppLink.route('/chats/$chatCompact'), '/chats/$chat');
      expect(
        AppLink.route('https://adify.example/chats/$chatCompact', site: site),
        '/chats/$chat',
      );
    });

    test('a shared listing link opens the listing', () {
      expect(
        AppLink.route('https://adify.example/listings/$listing', site: site),
        '/listings/$listing',
      );
    });

    test('the query, fragment, a trailing slash, and case do not matter', () {
      expect(
        AppLink.route(
          'https://ADIFY.example/orders/$order?utm_source=email#dispute',
          site: site,
        ),
        '/orders/$order',
      );
      expect(AppLink.route('/orders/$orderCompact?x=1'), '/orders/$order');
      expect(AppLink.route('/listings/$listing/'), '/listings/$listing');
      expect(AppLink.route('/orders/${order.toUpperCase()}'), '/orders/$order');
      expect(AppLink.route('  /orders/$order\n'), '/orders/$order');
    });

    test('plain http on the site host is accepted', () {
      expect(
        AppLink.route(
          'http://10.0.2.2:5173/orders/$order',
          site: Uri.parse('http://10.0.2.2:5173'),
        ),
        '/orders/$order',
      );
    });

    test('pages the app does not have are not routes', () {
      for (final link in [
        '/listings/mine',
        '/listings/new',
        '/listings/$listing/edit',
        '/orders',
        '/orders/',
        '/chats/$chat/files/1',
        '/profiles/digital-daily',
        '/notifications',
        '/',
        '/sign-in?next=%2Forders%2F$order',
      ]) {
        expect(AppLink.route(link, site: site), isNull, reason: link);
      }
    });

    test('junk and malformed IDs are not routes', () {
      for (final link in [
        '',
        'not a link',
        'orders/$order',
        '/orders/order-1',
        '/orders/${order.substring(1)}',
        // 22 characters, but the last one cannot end 16 bytes.
        '/orders/SltsfY6fSgucHS4_SltsfB',
        '/orders/%20',
        'http://[::1',
        'mailto:someone@adify.example',
        'adify://orders/$order',
      ]) {
        expect(AppLink.route(link, site: site), isNull, reason: link);
      }
    });

    test('links to other hosts are not routes', () {
      expect(
        AppLink.route('https://evil.example/orders/$order', site: site),
        isNull,
      );
      expect(
        AppLink.route(
          'https://adify.example.evil.test/orders/$order',
          site: site,
        ),
        isNull,
      );
      expect(AppLink.route('//evil.example/orders/$order', site: site), isNull);
      // Without a site, only paths count.
      expect(AppLink.route('https://adify.example/orders/$order'), isNull);
    });
  });

  group('recordUuid', () {
    test('decodes the web compact form', () {
      expect(AppLink.recordUuid(orderCompact), order);
      expect(AppLink.recordUuid('DxucHgAAQACAAAAAAAABAQ'), listing);
    });

    test('keeps a UUID and rejects anything else', () {
      expect(AppLink.recordUuid(chat), chat);
      expect(AppLink.recordUuid('mine'), isNull);
      expect(AppLink.recordUuid('chat-1'), isNull);
    });
  });

  test('claims the prefixes in the manifest', () {
    expect(AppLink.claims('/listings/mine'), isTrue);
    expect(AppLink.claims('/orders/$order'), isTrue);
    expect(AppLink.claims('/chats/'), isTrue);
    expect(AppLink.claims('/orders'), isFalse);
    expect(AppLink.claims('/profiles/x'), isFalse);
  });

  group('siteUrl', () {
    test('resolves paths against the site', () {
      expect(
        AppLink.siteUrl('/listings/mine?tab=paused', site).toString(),
        'https://adify.example/listings/mine?tab=paused',
      );
    });

    test('keeps links on the site and drops the rest', () {
      expect(
        AppLink.siteUrl('https://adify.example/legal/terms', site).toString(),
        'https://adify.example/legal/terms',
      );
      expect(AppLink.siteUrl('https://evil.example/x', site), isNull);
      expect(AppLink.siteUrl('javascript:alert(1)', site), isNull);
      expect(AppLink.siteUrl('nothing', site), isNull);
    });
  });
}
