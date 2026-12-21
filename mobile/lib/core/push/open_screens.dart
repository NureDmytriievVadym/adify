import 'package:material_ui/material_ui.dart';

/// The chat and order screens that exist right now, so that a push for one of
/// them reaches it (ADY-060). `PushController` asks; the screens join through
/// [CatchesUp].
class OpenScreens {
  final List<CatchesUp> _screens = [];

  /// A push for [route] arrived while Adify is in front, or its notification
  /// was [tapped]. Returns whether that record is on screen and loads the news,
  /// so that it need not be opened.
  bool pushArrived(String route, {bool tapped = false}) =>
      _screens.any((screen) => screen._takePush(route, tapped: tapped));
}

/// A screen of one record that loads what it missed when the user returns to
/// it: when Adify comes back to the front, and when the screen covering this
/// one closes. While covered it waits, because loading a chat marks its
/// messages as read, and the user has not seen them.
mixin CatchesUp<T extends StatefulWidget> on State<T> {
  /// `null` in a build without push; returning to the app still catches up.
  OpenScreens? get openScreens;

  /// The app route of the record, as push links name it.
  String get recordRoute;

  /// Reloads without a spinner, keeping what is on the screen.
  void catchUp();

  late final AppLifecycleListener _lifecycle;
  bool _missed = false;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: _returned);
    openScreens?._screens.add(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Also runs when the screen above this one closes.
    if (_missed && _isOnTop) _returned();
  }

  @override
  void dispose() {
    openScreens?._screens.remove(this);
    _lifecycle.dispose();
    super.dispose();
  }

  bool get _isOnTop => ModalRoute.of(context)?.isCurrent ?? true;

  void _returned() {
    _missed = !_isOnTop;
    if (!_missed) catchUp();
  }

  bool _takePush(String route, {required bool tapped}) {
    if (!mounted || route != recordRoute) return false;
    final lifecycle = WidgetsBinding.instance.lifecycleState;
    final inFront = lifecycle == null || lifecycle == AppLifecycleState.resumed;
    // Android may deliver a tap just before Adify is in front. Without a tap
    // the push stays a notification, and returning to Adify loads the news.
    if (!tapped && !inFront) return false;
    if (tapped) _uncover();
    _returned();
    return !_missed;
  }

  /// Closes an attachment or a sheet that this screen opened, so that a tap
  /// ends on the record. Another page of the app on top stays as it is.
  void _uncover() {
    final own = ModalRoute.of(context);
    if (own == null || own.isCurrent) return;
    Navigator.of(context)
        .popUntil((route) => route == own || route.settings is Page);
  }
}
