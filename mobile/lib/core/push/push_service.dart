import 'dart:async';

/// One push notification from the Adify backend (ADY-060), as far as the app
/// reads it.
///
/// The backend sends `notification` {title, body}, the Android channel and,
/// for chats, a tag that collapses the pushes of one chat; `data.kind` names
/// the event and `data.link` the page (`/chats/<uuid>`, `/orders/<uuid>`). A
/// notification about something without a page (a report outcome) has no link.
class PushMessage {
  const PushMessage({
    this.title,
    this.body,
    this.channel,
    this.tag,
    this.kind,
    this.link,
  });

  final String? title;
  final String? body;

  /// `android.notification.channel_id`, one of [PushChannel] ids.
  final String? channel;

  /// `android.notification.tag`: `chat-<chat id>` on chat pushes.
  final String? tag;

  final String? kind;

  /// `data.link`; `null` or empty when the notification has no page.
  final String? link;

  /// The channel to show this message on: the one the backend named, or the
  /// backend's own rule when it names none the app knows.
  PushChannel get showOn {
    for (final known in PushChannel.values) {
      if (known.id == channel) return known;
    }
    final kind = this.kind ?? '';
    if (kind.startsWith('chat_')) return PushChannel.chats;
    if (kind.startsWith('dispute_')) return PushChannel.disputes;
    return PushChannel.orders;
  }
}

/// The Android notification channels. Their ids are the backend's
/// `channel_id`s, so they must not change: Android keeps a channel's settings
/// under its id, and the user can turn each one off in system settings.
enum PushChannel {
  chats('chats', 'Chats', 'New messages in your chats.'),
  orders('orders', 'Orders', 'Order changes, payments, and price proposals.'),
  disputes(
    'disputes',
    'Disputes',
    'Disputes on your orders and evidence deadlines.',
  );

  const PushChannel(this.id, this.label, this.description);

  final String id;
  final String label;
  final String description;
}

/// The device side of push notifications: Firebase Cloud Messaging for the
/// token and the pushes, and Android notifications for the ones that arrive
/// while Adify is in front. `PushController` decides what to do with them.
///
/// Taps arrive from three places, all ending in `PendingLink.open`:
/// [launchMessage] (Adify was not running), [openedApp] (Adify was in the
/// background), and [shownTapped] (a notification [show] put up while Adify was
/// in front).
abstract interface class PushService {
  /// `false` in a build without Firebase options: nothing else may be called.
  bool get available;

  /// Connects to Firebase and creates the notification channels. Throws when
  /// Firebase rejects the options.
  Future<void> start();

  /// The notification whose tap started Adify, if any; only the first call
  /// returns it.
  Future<PushMessage?> launchMessage();

  /// Tapped pushes while Adify was in the background.
  Stream<PushMessage> get openedApp;

  /// Pushes that arrive while Adify is in front. Android shows none of these
  /// by itself.
  Stream<PushMessage> get foreground;

  /// Puts up [message] as a notification on its channel. A tap comes back on
  /// [shownTapped] with its link ('' when it has none).
  Future<void> show(PushMessage message);

  /// Links of tapped notifications that [show] put up; '' for none.
  Stream<String> get shownTapped;

  /// This device's FCM token, or `null` when Firebase has none yet.
  Future<String?> token();

  /// New tokens: Firebase rotates them now and then.
  Stream<String> get tokenRefreshed;

  /// Invalidates the token at Firebase, so that nothing sent to it arrives.
  Future<void> deleteToken();

  /// Whether Android lets Adify show notifications. On Android 13 and later
  /// that is the runtime permission; on 9–12 there is none, but the user can
  /// still turn notifications off in settings.
  Future<bool> notificationsEnabled();

  /// Asks for the notification permission where Android has one (13+);
  /// elsewhere only reports [notificationsEnabled].
  Future<bool> requestPermission();

  /// Opens Adify's notification settings.
  Future<void> openSettings();
}

/// A build without Firebase options: push is off and Firebase never runs.
class DisabledPushService implements PushService {
  const DisabledPushService();

  @override
  bool get available => false;

  @override
  Future<void> start() async {}

  @override
  Future<PushMessage?> launchMessage() async => null;

  @override
  Stream<PushMessage> get openedApp => const Stream.empty();

  @override
  Stream<PushMessage> get foreground => const Stream.empty();

  @override
  Future<void> show(PushMessage message) async {}

  @override
  Stream<String> get shownTapped => const Stream.empty();

  @override
  Future<String?> token() async => null;

  @override
  Stream<String> get tokenRefreshed => const Stream.empty();

  @override
  Future<void> deleteToken() async {}

  @override
  Future<bool> notificationsEnabled() async => false;

  @override
  Future<bool> requestPermission() async => false;

  @override
  Future<void> openSettings() async {}
}
