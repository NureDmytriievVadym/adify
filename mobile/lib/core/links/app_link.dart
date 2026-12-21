import 'dart:convert';

import '../router/app_router.dart';

/// Which app screen a web link opens (FR-131, ADY-063).
///
/// Links come from emails, messengers, push notifications, and Android itself
/// (App Links). They are web addresses, so they carry the record IDs the web
/// uses: a full UUID (`/orders/<uuid>` in emails, `/listings/<uuid>`) or the
/// web's 22-character compact form (`/orders/<compact>`, `/chats/<compact>`,
/// see `frontend/src/lib/routing/record-paths.ts`). Both open the same screen.
///
/// Everything here is pure, so the router, the push client, and the tests share
/// one reading of a link.
abstract final class AppLink {
  /// The path prefixes Adify claims in `AndroidManifest.xml`. Android opens
  /// Adify for every link under them, including pages the app does not have
  /// (`/listings/mine`); [claims] tells the router to send those to the website.
  static const List<String> prefixes = ['/listings/', '/orders/', '/chats/'];

  static final RegExp _uuid = RegExp(
    r'^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$',
    caseSensitive: false,
  );
  static final RegExp _compact = RegExp(r'^[A-Za-z0-9_-]{21}[AQgw]$');

  /// The app route for [link], such as `AppRoutes.order(uuid)`, or `null` when
  /// the link has no screen in the app.
  ///
  /// [link] is a path (`/orders/<id>`) or an absolute `http(s)` URL. An
  /// absolute URL counts only when its host is the host of [site], the Adify
  /// website; without [site], only paths are accepted. The query and fragment
  /// are ignored.
  static String? route(String link, {Uri? site}) {
    final uri = Uri.tryParse(link.trim());
    return uri == null ? null : routeOf(uri, site: site);
  }

  /// [route] for a parsed [uri].
  static String? routeOf(Uri uri, {Uri? site}) {
    if (!_isSite(uri, site)) return null;
    final segments = [...uri.pathSegments];
    // `/orders/<id>/` is the same page.
    if (segments.length == 3 && segments.last.isEmpty) segments.removeLast();
    if (segments.length != 2) return null;
    final id = recordUuid(segments[1]);
    if (id == null) return null;
    return switch (segments[0]) {
      'listings' => AppRoutes.listing(id),
      'orders' => AppRoutes.order(id),
      'chats' => AppRoutes.chat(id),
      _ => null,
    };
  }

  /// Whether [path] is under one of the [prefixes] Android sends to Adify.
  static bool claims(String path) => prefixes.any(path.startsWith);

  /// The absolute website address of [link] on [site]: a path is resolved
  /// against [site], and an absolute URL is kept when it is on [site]'s host.
  /// `null` for links to other hosts and for text that is not a link.
  static Uri? siteUrl(String link, Uri site) {
    final uri = Uri.tryParse(link.trim());
    if (uri == null || !_isSite(uri, site)) return null;
    if (uri.hasScheme) return uri;
    return site.replace(
      path: uri.path,
      query: uri.hasQuery ? uri.query : null,
      fragment: uri.hasFragment ? uri.fragment : null,
    );
  }

  /// The canonical lower-case UUID of a record ID written either way, or
  /// `null` when [id] is neither a UUID nor a compact ID.
  ///
  /// Ported from `recordUuid` in `frontend/src/lib/routing/record-paths.ts`:
  /// the compact form is the 16 UUID bytes in unpadded base64url.
  static String? recordUuid(String id) {
    if (_uuid.hasMatch(id)) return id.toLowerCase();
    if (!_compact.hasMatch(id)) return null;
    final bytes = base64Url.decode('$id==');
    final hex = [
      for (final byte in bytes) byte.toRadixString(16).padLeft(2, '0'),
    ].join();
    return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
  }

  /// A path (`/x`, no authority) or an `http(s)` URL on [site]'s host.
  static bool _isSite(Uri uri, Uri? site) {
    if (!uri.hasScheme) {
      return !uri.hasAuthority && uri.path.startsWith('/');
    }
    if (uri.scheme != 'https' && uri.scheme != 'http') return false;
    return site != null &&
        uri.host.isNotEmpty &&
        uri.host.toLowerCase() == site.host.toLowerCase();
  }
}
