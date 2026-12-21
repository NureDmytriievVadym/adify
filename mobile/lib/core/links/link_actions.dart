import 'package:flutter/services.dart';

/// The Android side of links (ADY-063): the share sheet, and the website for
/// pages the app does not have.
abstract interface class LinkActions {
  /// Opens [url] in a browser (a Custom Tab where the browser supports one).
  ///
  /// Android would hand a link Adify claims straight back to Adify, so the
  /// browser is picked explicitly. Returns `false` when there is no browser.
  Future<bool> openWebsite(Uri url);

  /// Opens the Android share sheet with [text], leaving Adify itself out.
  Future<void> share(String text, {String? subject});
}

/// Talks to `Links.kt`.
class ChannelLinkActions implements LinkActions {
  const ChannelLinkActions();

  static const _channel = MethodChannel('app.adify.android/links');

  @override
  Future<bool> openWebsite(Uri url) async =>
      await _channel.invokeMethod<bool>('openWebsite', {
        'url': url.toString(),
      }) ??
      false;

  @override
  Future<void> share(String text, {String? subject}) =>
      _channel.invokeMethod<void>('share', {'text': text, 'subject': subject});
}
