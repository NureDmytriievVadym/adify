import 'package:flutter/foundation.dart';

import '../router/app_router.dart';
import 'app_link.dart';
import 'link_actions.dart';

/// The screen a link asked for, kept until the user can see it (ADY-063).
///
/// A link may arrive while the stored session is still being restored, or
/// while nobody is signed in. The router then keeps the target here, shows the
/// splash or the sign-in screen, and opens the target once the user is signed
/// in. Shared content (ADY-061) still comes first; the link opens after it.
///
/// [open] is the entry point for links that do not come through Android's
/// route information, such as a tapped push notification:
///
/// ```dart
/// pendingLink.open(data.link); // '/orders/<id>' or 'https://<site>/orders/<id>'
/// ```
class PendingLink extends ChangeNotifier {
  PendingLink({this.site, this.actions});

  /// The Adify website. Absolute links count only on its host, and links to
  /// pages the app does not have open there.
  final Uri? site;

  /// Opens the website; without it such links are ignored.
  final LinkActions? actions;

  String? _route;
  bool _opened = false;

  /// The app route waiting to be opened, if any.
  String? get route => _route;

  /// Whether the waiting route came from [open] rather than [hold]. A link
  /// opened just now goes over whatever screen shows; a held one gives way if
  /// the user moves to another screen first, as after attaching a share.
  bool get opened => _route != null && _opened;

  /// Opens [link] in the app: at once when the user is signed in, otherwise
  /// after sign-in or session restore. A link to a page of the Adify website
  /// that the app does not have opens the website instead; anything else is
  /// ignored.
  void open(String link) {
    final route = AppLink.route(link, site: site);
    if (route != null) {
      _route = route;
      _opened = true;
      notifyListeners();
      return;
    }
    final url = site == null ? null : AppLink.siteUrl(link, site!);
    if (url != null) actions?.openWebsite(url);
  }

  /// Opens the home screen as [open] opens a link: for a tapped notification
  /// that has no page of its own, such as a report outcome (ADY-060).
  void openHome() {
    _route = AppRoutes.home;
    _opened = true;
    notifyListeners();
  }

  /// Keeps [route] without notifying. The router calls this from its redirect,
  /// where a notification would start another redirect.
  void hold(String route) {
    _route = route;
    _opened = false;
  }

  /// The waiting route, removed; `null` when there is none.
  String? take() {
    final route = _route;
    _route = null;
    _opened = false;
    return route;
  }
}
