import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import '../config/app_config.dart';
import 'push_service.dart';

/// [PushService] over Firebase Cloud Messaging and Android notifications.
///
/// Firebase is set up from [config] (the build's `--dart-define`s) rather than
/// from `google-services.json`, so the google-services Gradle plugin is not
/// applied. Pushes that arrive while Adify is in the background or not running
/// are shown by Android from their `notification` part on the backend's
/// channel; no background isolate runs.
class FirebasePushService implements PushService {
  FirebasePushService(this.config);

  final FirebaseConfig config;

  final FlutterLocalNotificationsPlugin _local =
      FlutterLocalNotificationsPlugin();

  // Single-subscription controllers keep events until PushController listens.
  final StreamController<PushMessage> _openedApp = StreamController();
  final StreamController<PushMessage> _foreground = StreamController();
  final StreamController<String> _shownTapped = StreamController();
  final StreamController<String> _tokens = StreamController();

  /// Ids for notifications without a tag; tagged ones replace each other.
  int _nextId = 1;

  AndroidFlutterLocalNotificationsPlugin? get _android => _local
      .resolvePlatformSpecificImplementation<
        AndroidFlutterLocalNotificationsPlugin
      >();

  @override
  bool get available => true;

  @override
  Future<void> start() async {
    await _local.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('@drawable/ic_notification'),
      ),
      onDidReceiveNotificationResponse: (response) =>
          _shownTapped.add(response.payload ?? ''),
    );
    for (final channel in PushChannel.values) {
      await _android?.createNotificationChannel(
        AndroidNotificationChannel(
          channel.id,
          channel.label,
          description: channel.description,
          importance: Importance.high,
        ),
      );
    }

    if (Firebase.apps.isEmpty) {
      await Firebase.initializeApp(
        options: FirebaseOptions(
          apiKey: config.apiKey,
          appId: config.appId,
          messagingSenderId: config.senderId,
          projectId: config.projectId,
        ),
      );
    }
    FirebaseMessaging.onMessage.listen((m) => _foreground.add(_read(m)));
    FirebaseMessaging.onMessageOpenedApp.listen(
      (m) => _openedApp.add(_read(m)),
    );
    // The backend sends to FCM registration tokens; the installation-ID API
    // that replaces them is opt-in and not what the backend stores.
    // ignore: deprecated_member_use
    FirebaseMessaging.instance.onTokenRefresh.listen(_tokens.add);
  }

  @override
  Future<PushMessage?> launchMessage() async {
    final remote = await FirebaseMessaging.instance.getInitialMessage();
    if (remote != null) return _read(remote);
    // A notification put up by [show] whose tap started Adify again.
    final launch = await _local.getNotificationAppLaunchDetails();
    if (launch == null || !launch.didNotificationLaunchApp) return null;
    return PushMessage(link: launch.notificationResponse?.payload);
  }

  @override
  Stream<PushMessage> get openedApp => _openedApp.stream;

  @override
  Stream<PushMessage> get foreground => _foreground.stream;

  @override
  Stream<String> get shownTapped => _shownTapped.stream;

  @override
  Stream<String> get tokenRefreshed => _tokens.stream;

  @override
  Future<void> show(PushMessage message) {
    final channel = message.showOn;
    final tag = message.tag;
    return _local.show(
      // FCM shows tagged pushes under id 0, so a chat's pushes replace each
      // other whoever shows them.
      id: tag == null ? _nextId++ : 0,
      title: message.title,
      body: message.body,
      payload: message.link ?? '',
      notificationDetails: NotificationDetails(
        android: AndroidNotificationDetails(
          channel.id,
          channel.label,
          channelDescription: channel.description,
          importance: Importance.high,
          priority: Priority.high,
          tag: tag,
        ),
      ),
    );
  }

  @override
  Future<String?> token() =>
      // ignore: deprecated_member_use, see start()
      FirebaseMessaging.instance.getToken();

  @override
  Future<void> deleteToken() =>
      // ignore: deprecated_member_use, see start()
      FirebaseMessaging.instance.deleteToken();

  @override
  Future<bool> notificationsEnabled() async =>
      await _android?.areNotificationsEnabled() ?? false;

  @override
  Future<bool> requestPermission() async =>
      await _android?.requestNotificationsPermission() ?? false;

  @override
  Future<void> openSettings() => _local.openAppNotificationSettings();

  static PushMessage _read(RemoteMessage message) {
    final notification = message.notification;
    String? data(String key) {
      final value = message.data[key];
      return value is String ? value : null;
    }

    return PushMessage(
      title: notification?.title,
      body: notification?.body,
      channel: notification?.android?.channelId,
      tag: notification?.android?.tag,
      kind: data('kind'),
      link: data('link'),
    );
  }
}
