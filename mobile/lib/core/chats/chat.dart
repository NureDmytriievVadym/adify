import '../listings/listing.dart' show ListingStatus, ListingType;

/// A conversation from the signed-in user's side (`GET /api/v1/chats`).
class Chat {
  const Chat({
    required this.id,
    required this.listing,
    required this.counterpart,
    required this.createdAt,
  });

  factory Chat.fromJson(Map<String, dynamic> json) {
    final listing = json['listing'];
    final counterpart = json['counterpart'];
    return Chat(
      id: _string(json, 'id'),
      listing: listing is Map<String, dynamic>
          ? ChatListing.fromJson(listing)
          : null,
      counterpart: ChatCounterpart.fromJson(
        counterpart is Map<String, dynamic>
            ? counterpart
            : throw const FormatException('Missing chat counterpart.'),
      ),
      createdAt: _date(json, 'created_at'),
    );
  }

  final String id;
  final ChatListing? listing;
  final ChatCounterpart counterpart;
  final DateTime createdAt;
}

class ChatListing {
  const ChatListing({
    required this.id,
    required this.ownerId,
    required this.title,
    required this.type,
    required this.status,
  });

  factory ChatListing.fromJson(Map<String, dynamic> json) => ChatListing(
    id: _string(json, 'id'),
    ownerId: _string(json, 'owner_id'),
    title: _string(json, 'title'),
    type: ListingType.fromJson(json['type']),
    status: ListingStatus.fromJson(json['status']),
  );

  final String id;
  final String ownerId;
  final String title;
  final ListingType type;
  final ListingStatus status;
}

class ChatCounterpart {
  const ChatCounterpart({
    required this.id,
    required this.displayName,
    required this.role,
  });

  factory ChatCounterpart.fromJson(Map<String, dynamic> json) =>
      ChatCounterpart(
        id: _string(json, 'id'),
        displayName: _string(json, 'display_name'),
        role: _string(json, 'role'),
      );

  final String id;
  final String displayName;
  final String role;

  String get initials {
    final parts = displayName.trim().split(RegExp(r'\s+'));
    final first = parts.first;
    final last = parts.length > 1 ? parts.last : parts.first;
    return '${first[0]}${last[0]}'.toUpperCase();
  }

  String get roleLabel => switch (role) {
    'provider' => 'Provider',
    'customer' => 'Customer',
    _ => role,
  };
}

/// A chat with its messages (`GET /api/v1/chats/{id}`).
class ChatThread {
  const ChatThread({required this.chat, required this.messages});

  final Chat chat;
  final List<ChatMessage> messages;
}

class ChatMessage {
  const ChatMessage({
    required this.id,
    required this.authorId,
    required this.text,
    required this.createdAt,
    required this.attachments,
    required this.unread,
  });

  factory ChatMessage.fromJson(Map<String, dynamic> json) => ChatMessage(
    id: _string(json, 'id'),
    authorId: _string(json, 'author_id'),
    text: json['text'] is String ? json['text'] as String : '',
    createdAt: _date(json, 'created_at'),
    attachments: _list(json['attachments'])
        .whereType<Map<String, dynamic>>()
        .map(ChatAttachment.fromJson)
        .toList(growable: false),
    unread: json['unread'] == true,
  );

  final String id;
  final String authorId;
  final String text;
  final DateTime createdAt;
  final List<ChatAttachment> attachments;
  final bool unread;

  ChatMessage copyWith({bool? unread}) => ChatMessage(
    id: id,
    authorId: authorId,
    text: text,
    createdAt: createdAt,
    attachments: attachments,
    unread: unread ?? this.unread,
  );
}

class ChatAttachment {
  const ChatAttachment({
    required this.id,
    required this.filename,
    required this.contentType,
    required this.size,
  });

  factory ChatAttachment.fromJson(Map<String, dynamic> json) => ChatAttachment(
    id: _string(json, 'id'),
    filename: _string(json, 'filename'),
    contentType: _string(json, 'content_type'),
    size: _int(json['size']),
  );

  final String id;
  final String filename;
  final String contentType;
  final int size;

  bool get isImage => contentType.startsWith('image/');
}

class UnreadSummary {
  const UnreadSummary({required this.count, required this.byChat});

  factory UnreadSummary.fromJson(Map<String, dynamic> json) {
    final raw = json['by_chat'];
    final byChat = <String, int>{};
    if (raw is Map) {
      raw.forEach((key, value) {
        if (key is String && value is num) byChat[key] = value.toInt();
      });
    }
    return UnreadSummary(
      count: json['count'] is num ? (json['count'] as num).toInt() : 0,
      byChat: byChat,
    );
  }

  final int count;
  final Map<String, int> byChat;

  int forChat(String chatId) => byChat[chatId] ?? 0;
}

String _string(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is String) return value;
  throw FormatException('Missing or invalid "$key" in the chat payload.');
}

int _int(Object? value) => switch (value) {
  int() => value,
  num() => value.toInt(),
  String() => int.tryParse(value) ?? 0,
  _ => 0,
};

DateTime _date(Map<String, dynamic> json, String key) {
  final raw = _string(json, key);
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) throw FormatException('Invalid date in "$key".');
  return parsed;
}

List<dynamic> _list(Object? value) => value is List ? value : const [];
