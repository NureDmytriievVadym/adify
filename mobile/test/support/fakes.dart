import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:adify_mobile/core/api/api_exception.dart';
import 'package:adify_mobile/core/auth/token_store.dart';
import 'package:adify_mobile/core/chats/chat.dart';
import 'package:adify_mobile/core/chats/chats_repository.dart';
import 'package:adify_mobile/core/device/device_file.dart';
import 'package:adify_mobile/core/device/device_files.dart';
import 'package:adify_mobile/core/links/link_actions.dart';
import 'package:adify_mobile/core/listings/listing.dart';
import 'package:adify_mobile/core/listings/listing_filters.dart';
import 'package:adify_mobile/core/listings/listings_repository.dart';
import 'package:adify_mobile/core/offline/connection_monitor.dart';
import 'package:adify_mobile/core/offline/offline_cache.dart';
import 'package:adify_mobile/core/offline/offline_store.dart';
import 'package:adify_mobile/core/orders/order.dart';
import 'package:adify_mobile/core/orders/orders_repository.dart';
import 'package:adify_mobile/core/push/push_prompt_store.dart';
import 'package:adify_mobile/core/push/push_service.dart';
import 'package:adify_mobile/core/theme/theme_store.dart';
import 'package:material_ui/material_ui.dart';

/// In-memory stand-in for the Android Keystore.
class MemoryTokenStore implements TokenStore {
  MemoryTokenStore([this.token]);

  String? token;

  @override
  Future<void> clear() async => token = null;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String value) async => token = value;
}

/// In-memory stand-in for the preferences-backed theme store.
class MemoryThemeStore implements ThemeStore {
  MemoryThemeStore([this.mode]);

  ThemeMode? mode;
  int writes = 0;

  @override
  Future<ThemeMode?> read() async => mode;

  @override
  Future<void> write(ThemeMode value) async {
    mode = value;
    writes++;
  }
}

/// In-memory stand-in for the files in the app's private storage.
class MemoryOfflineStore implements OfflineStore {
  final Map<String, String> documents = {};

  /// Makes every operation fail, as a full or broken storage would.
  bool broken = false;

  void _check() {
    if (broken) throw StateError('storage is broken');
  }

  @override
  Future<String?> read(String key) async {
    _check();
    return documents[key];
  }

  @override
  Future<void> write(String key, String value) async {
    _check();
    documents[key] = value;
  }

  @override
  Future<void> delete(String key) async {
    _check();
    documents.remove(key);
  }

  @override
  Future<List<String>> keys() async {
    _check();
    return documents.keys.toList();
  }

  @override
  Future<void> clear() async {
    _check();
    documents.clear();
  }
}

/// A connection that a test switches off and on. The probe answers according
/// to [networkUp].
class FakeConnection {
  bool networkUp = true;
  int probes = 0;

  late final ConnectionMonitor monitor = ConnectionMonitor(
    probe: () async {
      probes++;
      if (!networkUp) throw const ApiException.noConnection();
    },
  );

  void goOffline() {
    networkUp = false;
    monitor.report(reachable: false);
  }
}

/// The account payload returned by `/auth/sign-in` and `/auth/refresh`.
Map<String, dynamic> accountJson({String role = 'customer'}) => {
  'id': '0f1b9c1e-0000-4000-8000-000000000001',
  'display_name': 'Olena Marchenko',
  'public_slug': null,
  'email': 'olena.marchenko@demo.adify.app',
  'phone': '+380671234567',
  'role': role,
  'status': 'active',
  'email_verified': true,
  'phone_verified': true,
  'created_at': '2026-01-01T00:00:00Z',
};

/// A `TokenResponse` with `token_delivery: body`.
String tokensJson({
  String access = 'access-1',
  String refresh = 'refresh-1',
  int expiresIn = 900,
  String role = 'customer',
}) => jsonEncode({
  'access_token': access,
  'token_type': 'bearer',
  'expires_in': expiresIn,
  'refresh_token': refresh,
  'account': accountJson(role: role),
});

const sampleCategories = [
  Category(
    slug: 'digital-banner',
    name: 'Digital banner',
    active: true,
    position: 0,
  ),
  Category(
    slug: 'sponsored-article',
    name: 'Sponsored article',
    active: true,
    position: 1,
  ),
];

Listing sampleListing({
  String id = '0f1b9c1e-0000-4000-8000-000000000101',
  ListingType type = ListingType.offer,
  String category = 'digital-banner',
  String title = 'Banner on a technology blog',
  String description =
      'A 728x90 banner above the fold on a technology blog for one month.',
  double price = 2500,
  int? deliveryDays = 3,
  ListingStatus status = ListingStatus.active,
  String ownerName = 'Digital Daily',
}) => Listing(
  id: id,
  type: type,
  category: category,
  title: title,
  description: description,
  priceUah: price,
  deliveryDays: deliveryDays,
  specs: const [ListingSpec(label: 'Dimensions', value: '728 x 90 px')],
  audience: const ListingAudience(
    ageMin: 18,
    ageMax: 34,
    country: 'Ukraine',
    traits: ['tech-savvy'],
  ),
  owner: ListingOwner(id: 'owner-1', displayName: ownerName, role: 'provider'),
  attachments: const [],
  createdAt: DateTime.utc(2026, 12, 1),
  status: status,
  expiryDate: DateTime.utc(2027, 1, 1),
  expiresAt: DateTime.utc(2027, 1, 1, 21, 59),
);

class FakeListingsRepository implements ListingsRepository {
  FakeListingsRepository({
    List<Listing>? items,
    this.total,
    this.error,
    List<Category>? categories,
  }) : items = items ?? [sampleListing()],
       categoryList = categories ?? sampleCategories;

  List<Listing> items;
  int? total;
  ApiException? error;
  List<Category> categoryList;

  ListingFilters? lastFilters;
  int browseCalls = 0;
  int lastOffset = 0;
  int lastLimit = 0;

  @override
  Future<ListingPage> browse(
    ListingFilters filters, {
    int limit = 20,
    int offset = 0,
  }) async {
    browseCalls++;
    lastFilters = filters;
    lastOffset = offset;
    lastLimit = limit;
    if (error != null) throw error!;
    return ListingPage(items: items, total: total ?? items.length);
  }

  @override
  Future<Listing> byId(String id) async {
    if (error != null) throw error!;
    for (final listing in items) {
      if (listing.id == id) return listing;
    }
    throw const ApiException(
      statusCode: 404,
      message: 'This listing is not available',
    );
  }

  @override
  Future<List<Category>> categories() async => categoryList;
}

// ---------------------------------------------------------------- chats

/// The smallest valid PNG, for attachment preview tests.
final Uint8List onePixelPng = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jXv0AAAAASUVORK5CYII=',
);

Chat sampleChat({
  String id = 'chat-1',
  String listingTitle = 'Banner on a technology blog',
  String counterpartName = 'Digital Daily',
  String role = 'provider',
}) => Chat(
  id: id,
  listing: ChatListing(
    id: 'listing-1',
    ownerId: 'them',
    title: listingTitle,
    type: ListingType.offer,
    status: ListingStatus.active,
  ),
  counterpart: ChatCounterpart(
    id: 'them',
    displayName: counterpartName,
    role: role,
  ),
  createdAt: DateTime.utc(2026, 12, 1),
);

ChatAttachment sampleChatAttachment({
  String id = 'att-1',
  String filename = 'brief.pdf',
  String contentType = 'application/pdf',
  int size = 2048,
}) => ChatAttachment(
  id: id,
  filename: filename,
  contentType: contentType,
  size: size,
);

ChatMessage sampleMessage({
  String id = 'msg-1',
  String authorId = 'them',
  String text = 'Hello there',
  List<ChatAttachment> attachments = const [],
  bool unread = false,
  DateTime? createdAt,
}) => ChatMessage(
  id: id,
  authorId: authorId,
  text: text,
  createdAt: createdAt ?? DateTime.utc(2026, 12, 1, 10, 30),
  attachments: attachments,
  unread: unread,
);

class FakeChatsRepository implements ChatsRepository {
  FakeChatsRepository({
    List<Chat>? chatList,
    UnreadSummary? unreadSummary,
    ChatThread? thread,
    this.error,
  }) : chatList = chatList ?? [sampleChat()],
       unreadData = unreadSummary ?? const UnreadSummary(count: 0, byChat: {}),
       threadData =
           thread ??
           ChatThread(
             chat: sampleChat(),
             messages: [
               sampleMessage(id: 'msg-1', unread: true),
               sampleMessage(
                 id: 'msg-2',
                 authorId: 'me',
                 text: 'Hi, is the banner still available?',
               ),
             ],
           );

  List<Chat> chatList;
  UnreadSummary unreadData;
  ChatThread threadData;
  ApiException? error;
  Saved<List<Chat>>? savedChatList;
  Saved<ChatThread>? savedThreadData;
  UnreadSummary? savedUnread;
  bool failSend = false;

  /// Thrown instead of the general [failSend] error.
  ApiException? sendError;
  Uint8List attachmentData = Uint8List.fromList([1, 2, 3, 4]);
  Chat? startChatResult;

  int chatsCalls = 0;
  int threadCalls = 0;
  final List<String> threadIds = [];
  int saveThreadsCalls = 0;
  final List<List<String>> markedRead = [];
  final List<String> sentTexts = [];
  final List<List<OutgoingAttachment>> sentFiles = [];
  final List<String> fetchedAttachments = [];
  String? startedListingId;

  @override
  Future<List<Chat>> chats() async {
    chatsCalls++;
    if (error != null) throw error!;
    return chatList;
  }

  @override
  Future<UnreadSummary> unreadSummary() async {
    if (error != null) throw error!;
    return unreadData;
  }

  @override
  Future<ChatThread> thread(String chatId) async {
    threadCalls++;
    threadIds.add(chatId);
    if (error != null) throw error!;
    return threadData;
  }

  @override
  Future<Saved<List<Chat>>?> savedChats() async => savedChatList;

  @override
  Future<UnreadSummary?> savedUnreadSummary() async => savedUnread;

  @override
  Future<Saved<ChatThread>?> savedThread(String chatId) async =>
      savedThreadData;

  @override
  Future<void> saveThreads(List<Chat> chats, {UnreadSummary? unread}) async {
    saveThreadsCalls++;
  }

  @override
  Future<ChatMessage> sendText(String chatId, String text) async {
    if (sendError != null) throw sendError!;
    if (failSend) {
      throw const ApiException(message: 'Your message could not be sent.');
    }
    sentTexts.add(text);
    return sampleMessage(
      id: 'sent-${sentTexts.length}',
      authorId: 'me',
      text: text,
      createdAt: DateTime.utc(2026, 12, 1, 11),
    );
  }

  @override
  Future<ChatMessage> sendWithAttachments(
    String chatId, {
    required String text,
    required List<OutgoingAttachment> files,
  }) async {
    if (failSend) {
      throw const ApiException(message: 'Your message could not be sent.');
    }
    sentFiles.add(files);
    return sampleMessage(
      id: 'sent-file-${sentFiles.length}',
      authorId: 'me',
      text: text,
      createdAt: DateTime.utc(2026, 12, 1, 11, 5),
      attachments: [
        for (var i = 0; i < files.length; i++)
          ChatAttachment(
            id: 'upload-$i',
            filename: files[i].filename,
            contentType: 'application/octet-stream',
            size: files[i].bytes.length,
          ),
      ],
    );
  }

  @override
  Future<void> markRead(String chatId, List<String> messageIds) async {
    markedRead.add(messageIds);
  }

  @override
  Future<Uint8List> attachmentBytes(String chatId, String attachmentId) async {
    fetchedAttachments.add(attachmentId);
    if (error != null) throw error!;
    return attachmentData;
  }

  @override
  Future<Chat> startChat(String listingId) async {
    startedListingId = listingId;
    if (error != null) throw error!;
    return startChatResult ?? sampleChat();
  }
}

// ---------------------------------------------------------------- orders

const _customerParty = OrderParty(
  id: 'me',
  displayName: 'Olena Marchenko',
  role: 'customer',
);
const _providerParty = OrderParty(
  id: 'them',
  displayName: 'Digital Daily',
  role: 'provider',
);

Order sampleOrder({
  String id = 'order-1',
  OrderStatus status = OrderStatus.inProgress,
  String details = 'A 728x90 banner above the fold for one month.',
  double price = 2500,
  double? amountDueUah,
  DateTime? deadline,
  bool noDeadline = false,
  List<OrderStage>? stages,
  String? chatId = 'chat-1',
  bool isListingOwner = true,
  String listingTitle = 'Banner on a technology blog',
  List<OrderEvidence> evidence = const [],
  bool creativeUploadAllowed = false,
}) => Order(
  id: id,
  status: status,
  details: details,
  priceUah: price,
  amountDueUah: amountDueUah,
  deadline: noDeadline ? null : (deadline ?? DateTime.utc(2026, 12, 20)),
  stages:
      stages ??
      [
        OrderStage(
          id: 'stage-1',
          title: 'Design mockup',
          deadline: DateTime.utc(2026, 12, 10),
          completedAt: DateTime.utc(2026, 12, 9),
          completedBy: _providerParty,
        ),
        OrderStage(
          id: 'stage-2',
          title: 'Publish the banner',
          deadline: DateTime.utc(2026, 12, 18),
          completedAt: null,
          completedBy: null,
        ),
      ],
  listing: OrderListing(
    id: 'listing-1',
    title: listingTitle,
    type: ListingType.offer,
  ),
  chatId: chatId,
  isListingOwner: isListingOwner,
  customer: _customerParty,
  provider: _providerParty,
  createdAt: DateTime.utc(2026, 12, 1, 9),
  paidAt: DateTime.utc(2026, 12, 1, 9, 30),
  workStartedAt: DateTime.utc(2026, 12, 2, 10),
  completedAt: null,
  canceledAt: null,
  evidence: evidence,
  creativeUploadAllowed: creativeUploadAllowed,
);

class FakeOrdersRepository implements OrdersRepository {
  FakeOrdersRepository({List<Order>? orderList, this.error})
    : orderList = orderList ?? [sampleOrder()];

  List<Order> orderList;
  ApiException? error;
  Saved<List<Order>>? savedOrderList;
  int listCalls = 0;
  int detailCalls = 0;
  String? lastId;

  /// Thrown by the two uploads only.
  ApiException? uploadError;

  /// Holds the uploads back until completed, to look at the progress state.
  Completer<void>? uploadGate;
  CreativeUpload creativeAnswer = const CreativeUpload(
    accepted: true,
    report: [],
  );
  final List<({String orderId, String note, List<String> files})> sentEvidence =
      [];
  final List<({String orderId, String? file, String text})> sentCreatives = [];

  @override
  Future<Order> addEvidence(
    String orderId, {
    String note = '',
    List<DeviceFile> files = const [],
  }) async {
    sentEvidence.add((
      orderId: orderId,
      note: note,
      files: [for (final file in files) file.name],
    ));
    await uploadGate?.future;
    if (uploadError != null) throw uploadError!;
    return sampleOrder(
      id: orderId,
      evidence: [
        OrderEvidence(
          id: 'evidence-1',
          author: _providerParty,
          note: note.isEmpty ? null : note,
          files: [
            for (final file in files)
              EvidenceFile(filename: file.name, size: file.size),
          ],
          createdAt: DateTime.utc(2026, 12, 3, 12),
        ),
      ],
    );
  }

  @override
  Future<CreativeUpload> uploadCreative(
    String orderId, {
    DeviceFile? file,
    String text = '',
  }) async {
    sentCreatives.add((orderId: orderId, file: file?.name, text: text));
    await uploadGate?.future;
    if (uploadError != null) throw uploadError!;
    return creativeAnswer;
  }

  @override
  Future<List<Order>> myOrders() async {
    listCalls++;
    if (error != null) throw error!;
    return orderList;
  }

  @override
  Future<Saved<List<Order>>?> savedOrders() async => savedOrderList;

  @override
  Future<Saved<Order>?> savedOrder(String id) async {
    final saved = savedOrderList;
    if (saved == null) return null;
    for (final order in saved.value) {
      if (order.id == id) return Saved(order, saved.savedAt);
    }
    return null;
  }

  @override
  Future<Order> byId(String id) async {
    detailCalls++;
    lastId = id;
    if (error != null) throw error!;
    for (final order in orderList) {
      if (order.id == id) return order;
    }
    throw const ApiException(
      statusCode: 404,
      message: 'This order is not available.',
    );
  }
}

// ---------------------------------------------------------------- device

/// A file that exists only by name; deleting it is a no-op.
DeviceFile sampleDeviceFile([String name = 'screenshot.png']) =>
    DeviceFile(path: 'missing/$name', name: name, size: 2048);

class FakeDeviceFiles implements DeviceFiles {
  DeviceFile? photo;
  CameraProblem? cameraProblem;
  SharedContent? shared;
  int photosTaken = 0;
  int settingsOpened = 0;

  void Function()? _onShared;

  @override
  set onShared(void Function()? listener) => _onShared = listener;

  /// Another app shares [content] while Adify is running.
  void share(SharedContent content) {
    shared = content;
    _onShared?.call();
  }

  @override
  Future<DeviceFile?> takePhoto() async {
    photosTaken++;
    final problem = cameraProblem;
    if (problem != null) throw CameraException(problem);
    return photo;
  }

  @override
  Future<SharedContent?> takeShared() async {
    final content = shared;
    shared = null;
    return content;
  }

  @override
  Future<void> openAppSettings() async => settingsOpened++;
}

// ---------------------------------------------------------------- links

class FakeLinkActions implements LinkActions {
  final List<Uri> opened = [];
  final List<({String text, String? subject})> shared = [];

  @override
  Future<bool> openWebsite(Uri url) async {
    opened.add(url);
    return true;
  }

  @override
  Future<void> share(String text, {String? subject}) async {
    shared.add((text: text, subject: subject));
  }
}

// ---------------------------------------------------------------- push

/// Firebase and Android notifications as a test drives them: it delivers
/// pushes and taps, rotates the token, and answers the permission prompt.
class FakePushService implements PushService {
  FakePushService({
    this.currentToken = 'fcm-token-1',
    this.enabled = true,
    this.grant = true,
    this.launch,
  });

  String? currentToken;

  /// What Android reports for Adify's notifications.
  bool enabled;

  /// The answer to the permission prompt.
  bool grant;

  /// The push whose tap started the app.
  PushMessage? launch;

  /// Holds [deleteToken] back until completed.
  Completer<void>? deleteGate;

  /// Makes [deleteToken] fail, as without a connection.
  bool failDelete = false;

  /// Makes [start] fail, as Firebase does with options it rejects.
  bool failStart = false;

  int starts = 0;
  int prompts = 0;
  int settingsOpened = 0;
  int deletedTokens = 0;
  final List<PushMessage> shown = [];

  final StreamController<PushMessage> _openedApp = StreamController();
  final StreamController<PushMessage> _foreground = StreamController();
  final StreamController<String> _shownTapped = StreamController();
  final StreamController<String> _tokens = StreamController();

  /// The user taps a push while Adify is in the background.
  void tapInBackground(PushMessage message) => _openedApp.add(message);

  /// A push arrives while Adify is in front.
  void receiveInFront(PushMessage message) => _foreground.add(message);

  /// The user taps a notification that Adify put up with [show].
  void tapShown(PushMessage message) => _shownTapped.add(message.link ?? '');

  /// Firebase rotates the token.
  void rotateToken(String token) {
    currentToken = token;
    _tokens.add(token);
  }

  @override
  bool get available => true;

  @override
  Future<void> start() async {
    starts++;
    if (failStart) throw StateError('Firebase rejected the options');
  }

  @override
  Future<PushMessage?> launchMessage() async {
    final message = launch;
    launch = null;
    return message;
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
  Future<void> show(PushMessage message) async => shown.add(message);

  @override
  Future<String?> token() async => currentToken;

  @override
  Future<void> deleteToken() async {
    deletedTokens++;
    await deleteGate?.future;
    if (failDelete) throw StateError('No connection to Firebase');
    // Firebase makes a new token the next time one is asked for.
    currentToken = 'fcm-token-after-delete-$deletedTokens';
  }

  @override
  Future<bool> notificationsEnabled() async => enabled;

  @override
  Future<bool> requestPermission() async {
    prompts++;
    enabled = grant;
    return grant;
  }

  @override
  Future<void> openSettings() async => settingsOpened++;
}

class MemoryPushPromptStore implements PushPromptStore {
  MemoryPushPromptStore({this.wasAsked = false});

  bool wasAsked;

  @override
  Future<bool> asked() async => wasAsked;

  @override
  Future<void> markAsked() async => wasAsked = true;
}
